"""Validation: reproduce published numbers, cross-check sources, recompute headlines twice.

* Ember (12 Aug 2026, "Batteries have unlocked the era of anytime solar"): California's
  solar + battery share of 7-9pm demand (H1 2023: 6.8%; H1 2026: "more than a quarter") and
  Germany's solar share at noon in H1 2026 (55%), and India's fossil generation in H1 2023
  (135 GW at 1pm; 146 GW from 5pm to 7am). We compute several reasonable definitions and
  report each, so a gap can be traced to a definition, not hidden.
* Cross-source: EIA-930 (published) vs CAISO's own files (cross-check only), ONS vs Ember
  monthly, Energy-Charts vs SMARD, CAISO's 12.99 GW battery record (9 Jul 2026, 8:20pm, as
  reported by SEIA citing CAISO).
* Conventions: ONS hour-start test with solar geometry; balance closure per grid.
* Two ways: headline numbers recomputed in duckdb SQL from hourly.parquet and compared with
  the pandas pipeline (summary.json).

Outputs: data/processed/validation.json and validation.md.
"""

from __future__ import annotations

import json
import logging
from datetime import date

import numpy as np
import pandas as pd

from . import config as C
from .metrics import complete_days, in_window, wide
from .resources import guard

log = logging.getLogger("after_sunset.validate")
HOURLY = C.PROCESSED / "hourly.parquet"


def _w(grid: str) -> pd.DataFrame:
    long = pd.read_parquet(HOURLY, filters=[("grid", "==", grid)])
    return complete_days(wide(long, grid))


def _pos(s: pd.Series) -> pd.Series:
    return s.clip(lower=0)


# ------------------------------------------------------------------ Ember replications
def _caiso_w() -> pd.DataFrame:
    """CAISO's own 5-minute files as hourly means. Cross-check only: CAISO's terms of use
    restrict republishing, so these values never enter the published dataset."""
    from .harmonise import _long
    from .sources import caiso
    from .util import days

    ds = days(C.H1_2023.start, C.H1_2023.end) + days(C.LAST12.start, C.LAST12.end)
    h = caiso.hourly(ds)
    h = h[h["n_5min"] >= 10]  # drop hours with too few 5-minute readings
    cats = [c for c in C.CATEGORIES if c in h] + ["demand"]
    long = _long(h, "CA", caiso.TZ, "CAISO Today's Outlook (cross-check)", cats)
    return complete_days(wide(long.dropna(subset=["mw"]), "CA"))


def _share_row(window: str, hours: str, basis: str, num: float, den: float, ref) -> dict:
    return {
        "check": "Ember: California solar + batteries, share of 7-9pm",
        "window": window,
        "hours": hours,
        "basis": basis,
        "ours_pct": round(100 * num / den, 1),
        "ember_pct": ref,
    }


def ember_california() -> list[dict]:
    """Published dataset (EIA-930) first, then CAISO's own files as a cross-check.

    Ember's 7-9pm window is hours 19 and 20 (hour-start). EIA-930 stamps mark the hour's end;
    we convert them, and also show the hour before and after, so a one-hour convention
    difference would be visible rather than hidden."""
    rows = []
    side = pd.read_parquet(C.PROCESSED / "ca_side.parquet").set_index("ts_utc")
    w = _w("CA").join(side[["demand_reported"]], on="ts_utc")
    for key, win, ref in (("H1 2023", C.H1_2023, 6.8), ("H1 2026", C.H1_2026, "> 25")):
        ww = in_window(w, win.start, win.end)
        windows = (([18, 19], "18:00-19:59"), ([19, 20], "19:00-20:59"), ([20, 21], "20:00-21:59"))
        for hours, hlabel in windows:
            s = ww[ww["hour"].isin(hours)]
            num = _pos(s["solar"]).sum() + _pos(s["battery"]).sum()
            for basis, den in (
                ("EIA-930: demand excl. charging (net generation - interchange)", s["demand"].sum()),
                ("EIA-930: demand as reported (incl. battery charging)", s["demand_reported"].sum()),
            ):
                rows.append(_share_row(key, hlabel, basis, num, den, ref))
    local_gen = ["nuclear", "coal", "gas", "oil", "bio_other", "hydro", "wind", "solar", "battery", "other"]
    cw = _caiso_w()
    for key, win, ref in (("H1 2023", C.H1_2023, 6.8), ("H1 2026", C.H1_2026, "> 25")):
        s = in_window(cw, win.start, win.end)
        s = s[s["hour"].isin([19, 20])]
        num = _pos(s["solar"]).sum() + _pos(s["battery"]).sum()
        gen = sum(_pos(s[c]).sum() for c in local_gen if c in s)
        for basis, den in (
            ("CAISO files (cross-check): CAISO demand", s["demand"].sum()),
            ("CAISO files (cross-check): total supply", gen + _pos(s["imports_net"]).sum()),
            ("CAISO files (cross-check): local generation", gen),
        ):
            rows.append(_share_row(key, "19:00-20:59", basis, num, den, ref))
    return rows


def ember_germany() -> list[dict]:
    w = in_window(_w("DE"), C.H1_2026.start, C.H1_2026.end)
    side = pd.read_parquet(C.PROCESSED / "de_side.parquet").set_index("ts_utc")
    w = w.join(side[["demand_incl_self", "solar_total"]], on="ts_utc")
    gen_cols = [
        "nuclear",
        "coal",
        "gas",
        "oil",
        "bio_other",
        "hydro",
        "wind",
        "solar",
        "pumped_storage",
        "other",
    ]
    rows = []
    for hours, hlabel in (([12], "12:00-12:59"), ([11, 12, 13], "11:00-13:59")):
        s = w[w["hour"].isin(hours)]
        gen = sum(_pos(s[c]).sum() for c in gen_cols if c in s)
        rows.append(
            {
                "check": "Ember: Germany solar share at noon",
                "window": "H1 2026",
                "hours": hlabel,
                "basis": "public load, mean of daily shares",
                "ours_pct": round(100 * (s["solar"] / s["demand"]).mean(), 1),
                "ember_pct": 55.0,
            }
        )
        for basis, num, den in (
            ("public load", s["solar"].sum(), s["demand"].sum()),
            ("public generation", s["solar"].sum(), gen),
            (
                "total load incl. self-consumption (total solar)",
                s["solar_total"].sum(),
                s["demand_incl_self"].sum(),
            ),
        ):
            rows.append(
                {
                    "check": "Ember: Germany solar share at noon",
                    "window": "H1 2026",
                    "hours": hlabel,
                    "basis": basis,
                    "ours_pct": round(100 * num / den, 1),
                    "ember_pct": 55.0,
                }
            )
    return rows


# Ember: "fell to 125 GW at 1pm - around 10 GW below the 135 GW recorded at the same hour in
# H1 2023" and "Fossil generation between 5pm and 7am averaged 168 GW in H1 2026, up 22 GW
# from H1 2023", so 146 GW in H1 2023. Our India data end in June 2025, so only H1 2023 is
# checked.
EMBER_INDIA_H1_2023 = (
    ([13], "13:00-13:59", 135.0, "stated"),
    ([*range(17, 24), *range(0, 7)], "17:00-06:59", 146.0, "derived: 168 GW (H1 2026) minus 22 GW"),
)


def ember_india() -> list[dict]:
    w = in_window(_w("IN"), C.H1_2023.start, C.H1_2023.end)
    fossil = w["coal"] + w["gas"]
    rows = []
    for hours, label, ref, how in EMBER_INDIA_H1_2023:
        s = fossil[w["hour"].isin(hours)]
        rows.append(
            {
                "check": "Ember: India fossil generation, average day (GW)",
                "window": "H1 2023",
                "hours": label,
                "basis": "coal and lignite plus gas, NLDC SCADA, hourly medians",
                "ours_gw": round(float(s.mean()) / 1000, 1),
                "ember_gw": ref,
                "ember_figure": how,
                "days": int(w["date"].nunique()),
            }
        )
    return rows


# ------------------------------------------------------------------ cross-source
def eia_vs_caiso() -> dict:
    """EIA-930 (published dataset) against CAISO's own files, hour by hour."""
    import statsmodels.api as sm

    from .sources import eia930

    e = eia930.load_ba("CISO").set_index("ts_utc")
    cw = _caiso_w().set_index("ts_utc")
    j = cw.join(e.add_prefix("eia_"), how="inner")
    out: dict = {"hours": len(j)}
    for lag in (-1, 0, 1):
        out[f"solar_corr_lag{lag:+d}h"] = round(float(j["solar"].corr(j["eia_solar"].shift(lag))), 4)
    ratios = {}
    for c in ("solar", "wind", "gas", "hydro", "nuclear"):
        jj = j.dropna(subset=[c, f"eia_{c}"])
        ratios[c] = {
            "eia_over_caiso_mean": round(float(jj[f"eia_{c}"].mean() / jj[c].mean()), 3),
            "corr": round(float(jj[c].corr(jj[f"eia_{c}"])), 4),
        }
    out["by_source"] = ratios
    jb = j.dropna(subset=["battery", "eia_other"])
    out["eia_other_vs_caiso_battery_corr"] = round(float(jb["battery"].corr(jb["eia_other"])), 4)
    out["eia_other_minus_caiso_battery_median_mw"] = round(
        float((jb["eia_other"] - jb["battery"]).median()), 1
    )
    out["eia_battery_column_nonempty_hours"] = int(e["battery"].notna().sum()) if "battery" in e else 0
    dex = (j["eia_net_generation"] - j["eia_interchange"]).rename("dex")
    jd = pd.concat([dex, j["demand"]], axis=1).dropna()
    out["demand_excl_charging_vs_caiso_demand"] = {
        "median_diff_mw": round(float((jd["dex"] - jd["demand"]).median()), 0),
        "corr": round(float(jd["dex"].corr(jd["demand"])), 4),
    }
    jr = j.dropna(subset=["demand", "eia_demand", "battery"])
    charging = _pos(-jr["battery"]).rename("charging")
    fit = sm.OLS(jr["eia_demand"] - jr["demand"], sm.add_constant(charging)).fit()
    out["reported_demand_gap_fit"] = {
        "what": "EIA reported demand - CAISO demand = a + b * battery charging",
        "intercept_mw": round(float(fit.params["const"]), 0),
        "slope_per_mw_charging": round(float(fit.params["charging"]), 3),
        "r2": round(float(fit.rsquared), 3),
        "n": int(fit.nobs),
    }
    gap = (e["demand"] - (e["net_generation"] - e["interchange"])).dropna()
    out["eia_reported_demand_minus_ng_plus_ti"] = {
        "median_mw": round(float(gap.median()), 0),
        "p95_abs_mw": round(float(gap.abs().quantile(0.95)), 0),
    }
    # EIA's gas minus CAISO's, before and after the step on 16 Dec 2025 (issue 18).
    lt = j.index.tz_convert(C.GRIDS["CA"].tz)
    gd = j["eia_gas"] - j["gas"]
    gas = {}
    for a, b in (("2023-01-01", "2023-07-01"), ("2025-12-01", "2025-12-16"), ("2025-12-16", "2026-12-01")):
        m = (lt >= pd.Timestamp(a, tz=lt.tz)) & (lt < pd.Timestamp(b, tz=lt.tz))
        gas[f"from {a} to before {b}"] = {
            "mean_mw": round(float(gd[m].mean()), 0),
            "night_0_5h_mw": round(float(gd[m & (lt.hour <= 5)].mean()), 0),
            "midday_10_14h_mw": round(float(gd[m & (lt.hour >= 10) & (lt.hour <= 14)].mean()), 0),
        }
    out["gas_eia_minus_caiso"] = gas
    # The same headline metrics computed on CAISO's files, to show what the source choice moves.
    from .metrics import daily, mix

    s = json.loads((C.PROCESSED / "summary.json").read_text())["CA"]
    heads = {}
    for win in (C.H1_2023, C.H1_2026):
        cwin = in_window(cw.reset_index(), win.start, win.end)
        dd = daily(cwin)
        m = mix(cwin, [19, 20])
        heads[win.key] = {
            "battery_share_7_9pm": {
                "caiso_files": round(m.get("battery", float("nan")), 4),
                "eia_930": round(s[win.key]["evening_mix_7_9pm"]["battery"], 4),
            },
            "duck_depth_mw": {
                "caiso_files": round(float(dd["duck_depth"].mean()), 0),
                "eia_930": round(s[win.key]["duck_depth_mw"], 0),
            },
            "evening_ramp_3h_mw": {
                "caiso_files": round(float(dd["evening_ramp_3h"].mean()), 0),
                "eia_930": round(s[win.key]["evening_ramp_3h_mw"], 0),
            },
        }
    out["headlines_by_source"] = heads
    return out


def caiso_battery_record(day: date = date(2026, 7, 9)) -> dict:
    from .sources import caiso

    d = caiso.load_day(day)
    if d is None or "battery" not in d:
        return {"status": "no data"}
    i = d["battery"].idxmax()
    t = d.at[i, "ts_utc"].tz_convert(caiso.TZ)
    peak = float(d.at[i, "battery"])
    share = peak / float(d.at[i, "demand"]) if d.at[i, "demand"] else np.nan
    return {
        "day": str(day),
        "max_battery_mw_5min": round(peak, 0),
        "at_local": f"{t:%H:%M}",
        "share_of_demand_pct": round(100 * share, 1),
        "reported": "12,990 MW at 8:20pm, 36.3% of demand (SEIA, citing CAISO)",
    }


def ons_vs_ember() -> dict:
    from .sources import ember

    long = pd.read_parquet(HOURLY, filters=[("grid", "==", "BR")])
    w = long.pivot_table(index="ts_local", columns="category", values="mw", aggfunc="sum")
    m = w.resample("MS").sum(min_count=600) / 1e6  # MWh -> TWh; drop thin months
    e = ember.load(["Brazil"])
    e = e.pivot_table(index="Date", columns="Electricity source", values="Generation (TWh)", aggfunc="sum")
    e["thermal_fossil_nuclear"] = e[["Gas", "Coal", "Other fossil", "Nuclear"]].sum(axis=1)
    pairs = {"hydro": "Hydro", "wind": "Wind", "solar": "Solar", "thermal_mixed": "thermal_fossil_nuclear"}
    out = {}
    for ours, theirs in pairs.items():
        j = pd.concat([m[ours].rename("ons"), e[theirs].rename("ember")], axis=1, join="inner").dropna()
        for label, jj in (
            ("before 29 Apr 2023", j[j.index < "2023-04-01"]),
            ("from May 2023", j[j.index >= "2023-05-01"]),
        ):
            if len(jj):
                r = jj["ons"] / jj["ember"]
                out[f"{ours} {label}"] = {
                    "months": len(jj),
                    "median_ratio_ons_to_ember": round(float(r.median()), 3),
                    "min": round(float(r.min()), 3),
                    "max": round(float(r.max()), 3),
                }
    return out


def ec_vs_smard() -> dict:
    from .sources import smard

    sm_ = smard.load().pivot_table(index="ts_utc", columns="series", values="mw", aggfunc="sum")
    sm_["wind"] = sm_[["wind_onshore", "wind_offshore"]].sum(axis=1, min_count=2)
    long = pd.read_parquet(HOURLY, filters=[("grid", "==", "DE")])
    w = long.pivot_table(index="ts_utc", columns="category", values="mw", aggfunc="sum")
    out = {}
    for ours, theirs in (("solar", "solar"), ("wind", "wind"), ("demand", "demand")):
        best = None
        for lag in (-1, 0, 1):
            j = pd.concat([w[ours], sm_[theirs].shift(lag)], axis=1, join="inner").dropna()
            r = float(j.iloc[:, 0].corr(j.iloc[:, 1]))
            if best is None or r > best[1]:
                best = (lag, r, float(j.iloc[:, 0].sum() / j.iloc[:, 1].sum()), len(j))
        out[ours] = {
            "best_lag_h": best[0],
            "corr": round(best[1], 4),
            "ratio_energy_charts_to_smard": round(best[2], 3),
            "hours": best[3],
        }
    return out


def ons_hour_convention(year: int = 2025) -> dict:
    """Solar output vs the sun's elevation at mid-hour, if stamps are hour-start or hour-end."""
    import pvlib

    from .sources import ons

    b = ons.load_balanco([year])
    pts = {"NE": (-9.4, -40.5), "SE": (-20.0, -45.0)}
    out = {}
    for sub, (lat, lon) in pts.items():
        s = b[b["subsystem"] == sub].set_index("ts_local")["solar"]
        idx = s.index.tz_localize(ons.TZ)
        res = {}
        for conv, mid in (("hour-start", 30), ("hour-end", -30)):
            sp = pvlib.solarposition.get_solarposition(idx + pd.Timedelta(minutes=mid), lat, lon)
            elev = np.sin(np.radians(sp["apparent_elevation"].clip(lower=0))).to_numpy()
            res[conv] = round(float(np.corrcoef(elev, s.to_numpy())[0, 1]), 3)
        out[sub] = res
    return out


def closure_summary() -> dict:
    c = pd.read_csv(C.PROCESSED / "closure.csv", header=[0, 1], index_col=0)
    r = c["residual_pct"]
    return {
        g: {
            "p5_pct": float(r.loc[g, "5%"]),
            "median_pct": float(r.loc[g, "50%"]),
            "p95_pct": float(r.loc[g, "95%"]),
        }
        for g in r.index
    }


# ------------------------------------------------------------------ two ways
SQL_SHARE = """
WITH h AS (
  SELECT ts_utc, any_value(ts_local) AS ts_local,
         sum(mw) FILTER (WHERE category = '{num}') AS num,
         sum(mw) FILTER (WHERE category = 'demand') AS demand
  FROM read_parquet('{path}') WHERE grid = '{grid}' GROUP BY ts_utc),
d AS (SELECT CAST(ts_local AS DATE) AS day FROM h GROUP BY 1
      HAVING count(DISTINCT hour(ts_local)) >= 23)
SELECT avg(num) / avg(demand) FROM h
WHERE CAST(ts_local AS DATE) IN (SELECT day FROM d)
  AND CAST(ts_local AS DATE) BETWEEN DATE '{start}' AND DATE '{end}'
  AND hour(ts_local) IN ({hours})
"""

SQL_DUCK = """
WITH h AS (
  SELECT ts_utc, any_value(ts_local) AS ts_local,
         sum(mw) FILTER (WHERE category = 'demand')
           - coalesce(sum(mw) FILTER (WHERE category = 'solar'), 0)
           - coalesce(sum(mw) FILTER (WHERE category = 'wind'), 0) AS nl
  FROM read_parquet('{path}') WHERE grid = '{grid}' GROUP BY ts_utc),
d AS (SELECT CAST(ts_local AS DATE) AS day,
             max(nl) FILTER (WHERE hour(ts_local) BETWEEN 16 AND 23)
           - min(nl) FILTER (WHERE hour(ts_local) BETWEEN 9 AND 15) AS depth
      FROM h GROUP BY 1
      HAVING count(DISTINCT hour(ts_local)) >= 23 AND count(nl) = count(*))
SELECT avg(depth) FROM d WHERE day BETWEEN DATE '{start}' AND DATE '{end}'
"""


# ------------------------------------------------------------------ timing against the sun
TIMING_LIMIT_H = 0.5


def timing_offset(s: pd.Series, lat: float, lon: float, tz: str) -> pd.Series:
    """How far an hourly solar series lags the sun, by local month, in hours.

    For each month: the output-weighted mean local hour of the series minus the same for
    clear-sky irradiance (pvlib, Ineichen model, at mid-hour). Stamps are hour-start UTC.
    A correct series sits within a few tenths of zero (panel orientation and tracking move it
    a little). A series stamped one hour late sits near +1.
    """
    import pvlib

    s = s.dropna().clip(lower=0).sort_index()
    ghi = pvlib.location.Location(lat, lon, tz=tz).get_clearsky(
        s.index + pd.Timedelta(minutes=30), model="ineichen"
    )["ghi"]
    lt = s.index.tz_convert(tz)
    df = pd.DataFrame({"s": s.to_numpy(), "cs": ghi.to_numpy(), "h": lt.hour, "m": lt.strftime("%Y-%m")})

    def lag(d: pd.DataFrame) -> float:
        return float((d["h"] * d["s"]).sum() / d["s"].sum() - (d["h"] * d["cs"]).sum() / d["cs"].sum())

    return df.groupby("m")[["s", "cs", "h"]].apply(lag)


def solar_timing() -> dict:
    """Does each grid's solar output line up with the sun? (DATA_ISSUES.md, issue 18.)

    Run on the published hourly data and on every month of EIA-930's California files,
    including the months the pipeline drops.
    """
    from .sources import eia930

    out: dict = {"what": "monthly lag of solar output behind clear-sky sunlight (hours)"}
    out["limit_h"] = TIMING_LIMIT_H
    long = pd.read_parquet(HOURLY, filters=[("category", "==", "solar")])
    pub = {}
    for g, part in long.groupby("grid"):
        grid = C.GRIDS[g]
        off = timing_offset(part.set_index("ts_utc")["mw"], grid.sun_lat, grid.sun_lon, grid.tz)
        pub[g] = {m: round(v, 2) for m, v in off.items()}
    out["published"] = pub
    ca = C.GRIDS["CA"]
    raw = timing_offset(eia930.load_ba("CISO").set_index("ts_utc")["solar"], ca.sun_lat, ca.sun_lon, ca.tz)
    out["eia930_ciso_all_months"] = {m: round(v, 2) for m, v in raw.items()}
    out["flagged_published"] = [
        f"{g} {m}" for g, d in pub.items() for m, v in d.items() if abs(v) > TIMING_LIMIT_H
    ]
    out["flagged_eia930_ciso"] = [
        m for m, v in out["eia930_ciso_all_months"].items() if abs(v) > TIMING_LIMIT_H
    ]
    return out


def two_ways() -> list[dict]:
    import duckdb

    s = json.loads((C.PROCESSED / "summary.json").read_text())
    con = duckdb.connect()
    rows = []
    for grid, num, win, hours in (
        ("CA", "battery", C.H1_2026, "19, 20"),
        ("BR", "hydro", C.H1_2026, "19, 20"),
        ("DE", "solar", C.H1_2026, "11, 12, 13"),
    ):
        q = SQL_SHARE.format(path=HOURLY, grid=grid, num=num, start=win.start, end=win.end, hours=hours)
        sql = float(con.execute(q).fetchone()[0])
        key = "evening_mix_7_9pm" if hours == "19, 20" else "midday_mix_11_14"
        pd_val = float(s[grid][win.key][key][num])
        rows.append(
            {
                "what": f"{grid} {win.key} {num} share, hours {hours}",
                "pandas": round(pd_val, 6),
                "duckdb_sql": round(sql, 6),
                "match": abs(pd_val - sql) < 1e-9,
            }
        )
    for grid, win in (("BR", C.H1_2026), ("CA", C.H1_2026), ("DE", C.H1_2026), ("IN", C.H1_2023)):
        if grid not in s or win.key not in s[grid]:
            continue
        q = SQL_DUCK.format(path=HOURLY, grid=grid, start=win.start, end=win.end)
        sql = float(con.execute(q).fetchone()[0])
        pd_val = float(s[grid][win.key]["duck_depth_mw"])
        rows.append(
            {
                "what": f"{grid} {win.key} mean duck depth (MW)",
                "pandas": round(pd_val, 3),
                "duckdb_sql": round(sql, 3),
                "match": abs(pd_val - sql) < 1e-6,
            }
        )
    return rows


# ------------------------------------------------------------------ build
def _md(v: dict) -> str:
    lines = ["# Validation", "", f"Pipeline run: {pd.Timestamp.now(tz='UTC'):%Y-%m-%d %H:%M} UTC.", ""]
    lines += [
        "## Ember's published numbers",
        "",
        "| Check | Window | Hours | Basis | Ours (%) | Ember (%) |",
        "|---|---|---|---|---|---|",
    ]
    for r in v["ember_california"] + v["ember_germany"]:
        cells = (r["check"], r["window"], r["hours"], r["basis"], r["ours_pct"], r["ember_pct"])
        lines.append("| " + " | ".join(str(c) for c in cells) + " |")
    if isinstance(v.get("ember_india"), list):
        lines += [
            "",
            "| Check | Window | Hours | Basis | Ours (GW) | Ember (GW) | Ember's figure |",
            "|---|---|---|---|---|---|---|",
        ]
        for r in v["ember_india"]:
            cells = (
                r["check"],
                r["window"],
                r["hours"],
                r["basis"],
                r["ours_gw"],
                r["ember_gw"],
                r["ember_figure"],
            )
            lines.append("| " + " | ".join(str(c) for c in cells) + " |")
    lines += [
        "",
        "## Two ways (pandas vs duckdb SQL)",
        "",
        "| Number | pandas | duckdb SQL | Match |",
        "|---|---|---|---|",
    ]
    for r in v["two_ways"]:
        lines.append(f"| {r['what']} | {r['pandas']} | {r['duckdb_sql']} | {'yes' if r['match'] else 'NO'} |")
    for k in (
        "eia_vs_caiso",
        "caiso_battery_record",
        "ons_vs_ember",
        "ec_vs_smard",
        "ons_hour_convention",
        "closure",
    ):
        lines += ["", f"## {k}", "", "```json", json.dumps(v[k], indent=1, default=str), "```"]
    return "\n".join(lines) + "\n"


def build() -> dict:
    guard("validate")
    v: dict = {}
    for name, fn in (
        ("ember_california", ember_california),
        ("ember_germany", ember_germany),
        ("ember_india", ember_india),
        ("two_ways", two_ways),
        ("eia_vs_caiso", eia_vs_caiso),
        ("caiso_battery_record", caiso_battery_record),
        ("ons_vs_ember", ons_vs_ember),
        ("ec_vs_smard", ec_vs_smard),
        ("ons_hour_convention", ons_hour_convention),
        ("solar_timing", solar_timing),
        ("closure", closure_summary),
    ):
        try:
            v[name] = fn()
        except Exception as e:
            log.exception("validation %s failed", name)
            v[name] = {"error": repr(e)}
    (C.PROCESSED / "validation.json").write_text(json.dumps(v, indent=2, default=str))
    (C.PROCESSED / "validation.md").write_text(_md(v))
    return v
