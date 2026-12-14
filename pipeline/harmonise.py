"""Put the grids on one footing: hourly, hour-start, UTC plus local wall time, common
categories, MW averaged over the hour. Storage and imports are net (+ = supply to the grid).

Output: data/processed/hourly.parquet (long: grid, ts_utc, ts_local, category, mw, source)
plus side series that are not part of the supply balance (rooftop estimates, alternative
load definitions) and a closure table (how well each grid's balance adds up).
"""

from __future__ import annotations

import json
import logging

import numpy as np
import pandas as pd

from . import config as C
from .resources import guard

log = logging.getLogger("after_sunset.harmonise")
OUT = C.PROCESSED


def _long(w: pd.DataFrame, grid: str, tz: str, source: str, cats: list[str]) -> pd.DataFrame:
    w = w.copy()
    w["ts_local"] = w["ts_utc"].dt.tz_convert(tz).dt.tz_localize(None)
    m = w.melt(
        id_vars=["ts_utc", "ts_local"],
        value_vars=[c for c in cats if c in w],
        var_name="category",
        value_name="mw",
    )
    m["grid"] = grid
    m["source"] = source
    return m[["grid", "ts_utc", "ts_local", "category", "mw", "source"]]


# ------------------------------------------------------------------ Brazil (ONS)
def brazil() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    from .sources import ons

    b = ons.load_balanco([2023, 2024, 2025, 2026])
    sin = b[b["subsystem"] == "SIN"].copy()
    # Verified: din_instante marks the START of the hour (solar-geometry test, METHODS.md).
    sin["ts_utc"] = sin["ts_local"].dt.tz_localize(ons.TZ).dt.tz_convert("UTC")
    sign, ev = best_sign(sin, "interchange", "Brazil interchange")  # ONS: + = export
    sin["imports_net"] = sign * sin["interchange"]
    cats = ["hydro", "thermal_mixed", "wind", "solar", "imports_net", "demand"]
    long = _long(sin, "BR", ons.TZ, "ONS balanco_energia_subsistema_ho (SIN)", cats)

    # Rooftop/distributed generation estimate (MMGD), sum of subsystems, hourly mean.
    side = pd.DataFrame()
    c = ons.load_carga()
    if not c.empty:
        # The API labels each half-hour by its END (first stamp of a local day is 00:30;
        # fit to the hourly balance: corr 0.985 end-labelled vs 0.978 start-labelled).
        # Shift back 30 min before flooring, so 12:30 and 13:00 both belong to hour 12.
        c["hour_utc"] = (c["ts_utc"] - pd.Timedelta(minutes=30)).dt.floor("h")
        per_area = c.groupby(["cod_areacarga", "hour_utc"])[["val_cargammgd", "val_cargaglobal"]].mean()
        n_areas = per_area.groupby("hour_utc").size()
        full = n_areas[n_areas == len(C.ONS_CARGA_AREAS)].index  # all four regions present
        g = (
            per_area.groupby("hour_utc")
            .sum(min_count=1)
            .loc[full]
            .reset_index()
            .rename(columns={"hour_utc": "ts_utc"})
        )
        log.info(
            "Brazil rooftop estimate: %d hours with all regions, %d dropped",
            len(full),
            int((n_areas < len(C.ONS_CARGA_AREAS)).sum()),
        )
        g["ts_local"] = g["ts_utc"].dt.tz_convert(ons.TZ).dt.tz_localize(None)
        side = g.rename(columns={"val_cargammgd": "rooftop_est", "val_cargaglobal": "load_global"})
        side["grid"] = "BR"
    return long, side, {"br_interchange": ev}


# ------------------------------------------------------------------ California (EIA-930, CISO)
CA_SOURCE = "EIA-930 hourly, California ISO balancing area (CISO)"


def california_from_eia(e: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Map EIA-930 CISO columns to our categories. Returns (wide, side).

    Why EIA-930 and not CAISO's own files: EIA-930 is US public domain. CAISO's terms of use
    restrict republishing material or information from its website, so CAISO's files serve
    only as a cross-check (validate.py) and are never redistributed.

    EIA-930 quirks for CISO (DATA_ISSUES.md, issues 8 and 16):
    * batteries are reported under "Other Fuel Sources" (the Battery Storage column is empty);
    * EIA's demand column includes battery charging. We use net generation minus total
      interchange, which excludes charging (as CAISO's demand does) and closes the balance by
      construction. EIA's own demand goes to the side table;
    * hydro and pumped storage are one column in 2023 and two from 2025; we add them;
    * geothermal has its own column only from 2025 (category "other"); there is no biomass.
    """
    w = pd.DataFrame({"ts_utc": e["ts_utc"]})
    w["demand"] = e["net_generation"] - e["interchange"]
    w["imports_net"] = -e["interchange"]  # EIA: + = net export
    w["battery"] = e["other"]
    w["hydro"] = e[[c for c in ("hydro", "pumped_storage") if c in e]].sum(axis=1, min_count=1)
    for c in ("solar", "wind", "gas", "nuclear", "coal", "oil"):
        if c in e:
            w[c] = e[c]
    if "geothermal" in e:
        w["other"] = e["geothermal"]
    side = pd.DataFrame(
        {
            "ts_utc": e["ts_utc"],
            "demand_reported": e["demand"],
            "charging": (-e["other"]).clip(lower=0),
            "grid": "CA",
        }
    )
    return w, side


def california() -> tuple[pd.DataFrame, pd.DataFrame]:
    from .sources import eia930

    e = eia930.load_ba("CISO")
    if e.empty:
        return pd.DataFrame(), pd.DataFrame()
    # Keep only the study windows (config.WINDOWS). The bulk files also hold months we do not use.
    local = e["ts_utc"].dt.tz_convert("America/Los_Angeles").dt.date
    keep = np.zeros(len(e), dtype=bool)
    for win in C.WINDOWS.values():
        keep |= ((local >= win.start) & (local <= win.end)).to_numpy()
    w, side = california_from_eia(e[keep].reset_index(drop=True))
    cats = [c for c in C.CATEGORIES if c in w] + ["demand"]
    return _long(w, "CA", "America/Los_Angeles", CA_SOURCE, cats), side


# ------------------------------------------------------------------ Germany (Energy-Charts)
def best_sign(w: pd.DataFrame, raw: str, label: str) -> tuple[int, dict]:
    """Sign that turns a raw exchange column into imports (+ = supply) by closing the balance.

    Publishers differ (ONS: + = export; Energy-Charts: + = import). We test both signs and keep
    the one with the smaller median |demand - supply|, and log both errors as evidence.
    """
    gen_cols = [c for c in C.CATEGORIES if c in w and c != "imports_net"]
    gen = w[gen_cols].sum(axis=1)
    errs = {s: float(np.nanmedian(np.abs(w["demand"] - gen - s * w[raw]))) for s in (1, -1)}
    sign = min(errs, key=errs.get)
    ev = {"sign": sign, "median_abs_residual_mw": {f"{k:+d}": round(v, 1) for k, v in errs.items()}}
    log.info("%s sign: %+d (median |residual| by sign: %s)", label, sign, ev["median_abs_residual_mw"])
    return sign, ev


def germany() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    from .sources import energy_charts as ec

    p = ec.load("public_power")
    if p.empty:
        return pd.DataFrame(), pd.DataFrame(), {}
    p["ts_utc"] = p["ts_utc"].dt.floor("h")
    # Hourly mean of each named 15-min series, then summed by category. Pumped storage
    # generation (+) and consumption (-) are two series, so their sum is the hourly net.
    w = (
        p.groupby(["ts_utc", "name", "category"])["mw"]
        .mean()
        .groupby(["ts_utc", "category"])
        .sum(min_count=1)
        .unstack("category")
        .reset_index()
    )
    sign, ev = best_sign(w, "trade_raw", "Germany cross-border trading")
    w["imports_net"] = sign * w["trade_raw"]
    cats = [c for c in C.CATEGORIES if c in w] + ["demand"]
    long = _long(w, "DE", "Europe/Berlin", "Energy-Charts public_power (Fraunhofer ISE)", cats)

    side = pd.DataFrame()
    t = ec.load("total_power")
    if not t.empty:
        t["ts_utc"] = t["ts_utc"].dt.floor("h")
        tw = t.groupby(["ts_utc", "name"])["mw"].mean().unstack("name").reset_index()
        keep = {"Load (incl. self-consumption)": "demand_incl_self", "Solar": "solar_total"}
        side = tw[["ts_utc"] + [k for k in keep if k in tw]].rename(columns=keep)
        side["grid"] = "DE"
    return long, side, {"de_trade": ev}


# ------------------------------------------------------------------ India (NLDC SCADA, Mendeley)
IN_SOURCE = (
    "NLDC SCADA readings via Mendeley Data (Mukherjee, Kalita and Kumar 2025, "
    "doi:10.17632/y58jknpgs8.2), CC BY 4.0"
)


def india() -> pd.DataFrame:
    """India from the national load despatch centre's SCADA readings (mendeley_india.py).

    Jan-Jun 2023 has every source; NLDC's "thermal only" (coal and lignite) maps to coal.
    From Jan 2024 to 24 Jun 2025 only demand, wind and solar exist, so those days give net
    load but no split by source. Stamps are Indian Standard Time, hour start; validate.py
    checks them against the sun. Supply exceeds demand by several GW (DATA_ISSUES.md issue 20),
    so India's closure residual is negative.
    """
    from .sources import mendeley_india as mi

    h = mi.load()
    if h.empty:
        return pd.DataFrame()
    h["ts_utc"] = h["ts_local"].dt.tz_localize(mi.TZ).dt.tz_convert("UTC")
    cats = [*mi.SUPPLY, "demand"]
    return _long(h, "IN", mi.TZ, IN_SOURCE, cats)


# ------------------------------------------------------------------ build
def closure(long: pd.DataFrame) -> pd.DataFrame:
    """Residual = demand - sum(supply categories). Small residuals mean the balance adds up.
    Only hours that report more than wind and solar count."""
    w = long.pivot_table(index=["grid", "ts_utc"], columns="category", values="mw", aggfunc="sum")
    supply = [c for c in C.CATEGORIES if c in w]
    # Hours with only wind and solar reported (India from 2024) have no balance to close.
    w = w[w[[c for c in supply if c not in ("wind", "solar")]].notna().any(axis=1)]
    w["residual"] = w["demand"] - w[supply].sum(axis=1, min_count=1)
    w["residual_pct"] = 100 * w["residual"] / w["demand"]
    return w.groupby("grid")[["residual", "residual_pct"]].describe(percentiles=[0.05, 0.5, 0.95]).round(2)


def drop_excluded(long: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Drop the local-date ranges in config.EXCLUDED. Returns the rest and rows dropped per range."""
    drop = pd.Series(False, index=long.index)
    counts = {}
    for grid, ranges in C.EXCLUDED.items():
        rows = long["grid"] == grid
        day = long.loc[rows, "ts_utc"].dt.tz_convert(C.GRIDS[grid].tz).dt.date
        for start, end, why in ranges:
            hit = (day >= start) & (day <= end)
            counts[f"{grid} {start} to {end} ({why})"] = int(hit.sum())
            drop.loc[hit[hit].index] = True
    return long[~drop].reset_index(drop=True), counts


def build() -> None:
    guard("harmonise")
    parts, notes = [], {}
    br, br_side, n = brazil()
    notes.update(n)
    parts.append(br)
    ca, ca_side = california()
    if not ca.empty:
        parts.append(ca)
        ca_side.to_parquet(OUT / "ca_side.parquet", index=False)
    de, de_side, n = germany()
    notes.update(n)
    if not de.empty:
        parts.append(de)
    ind = india()
    if not ind.empty:
        parts.append(ind)
    long = pd.concat(parts, ignore_index=True)
    long = long.dropna(subset=["mw"])
    long, notes["excluded_rows"] = drop_excluded(long)
    for k, n in notes["excluded_rows"].items():
        log.info("excluded %d rows: %s", n, k)
    key = ["grid", "ts_utc", "category"]
    dups = long.duplicated(key, keep=False)
    notes["duplicate_rows"] = long[dups].groupby("grid").size().to_dict()
    if dups.any():  # keep the last row: sources append revisions at the end
        log.warning("duplicate (grid, hour, category) rows: %s", notes["duplicate_rows"])
        long = long.drop_duplicates(key, keep="last")
    long = long.sort_values(key).reset_index(drop=True)
    long.to_parquet(OUT / "hourly.parquet", index=False)
    if not br_side.empty:
        br_side.to_parquet(OUT / "br_rooftop_est.parquet", index=False)
    if not de_side.empty:
        de_side.to_parquet(OUT / "de_side.parquet", index=False)
    cl = closure(long)
    cl.to_csv(OUT / "closure.csv")
    (OUT / "harmonise_notes.json").write_text(json.dumps(notes, indent=2))
    counts = long.groupby("grid")["ts_utc"].agg(["min", "max", "nunique"])
    log.info("harmonised hourly rows: %d\n%s\nclosure:\n%s", len(long), counts, cl)
