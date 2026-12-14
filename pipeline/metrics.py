"""Sunset metrics, computed the same way for every grid.

Definitions (also in METHODS.md):
* net load = demand - solar - wind (MW)
* duck depth = evening max of net load (16:00-23:59) - midday min (09:00-15:59), local time
* evening ramp = largest 3-hour rise in net load starting between 12:00 and 20:00 local
* ramp split = change in each source between the midday low and the evening peak of net
  load; the closure residual is what the reported sources do not explain
* evening mix = share of demand met by each source at 19:00-20:59 local (Ember's "7-9pm")
* after-sunset mix = the same for the first three whole hours after local sunset
"""

from __future__ import annotations

import json
import logging
import math

import numpy as np
import pandas as pd

from . import config as C
from .resources import guard

log = logging.getLogger("after_sunset.metrics")
OUT = C.PROCESSED / "metrics"
DISPATCH = [
    "hydro",
    "thermal_mixed",
    "gas",
    "coal",
    "oil",
    "nuclear",
    "bio_other",
    "pumped_storage",
    "battery",
    "imports_net",
    "other",
]
MIDDAY = range(9, 16)
EVENING = range(16, 24)


def wide(long: pd.DataFrame, grid: str) -> pd.DataFrame:
    # Drop missing values first: pivot_table's "sum" would turn an all-missing cell into 0.
    g = long[(long["grid"] == grid) & long["mw"].notna()]
    w = g.pivot_table(index=["ts_utc", "ts_local"], columns="category", values="mw", aggfunc="sum")
    w = w.reset_index().sort_values("ts_utc").reset_index(drop=True)
    for c in ("solar", "wind"):
        if c not in w:
            w[c] = 0.0
    w["date"] = w["ts_local"].dt.date
    w["hour"] = w["ts_local"].dt.hour
    # A source with no value all day was not running (Germany's nuclear after 15 Apr 2023):
    # count it as 0, or averages would only cover the days it ran. Gaps inside a day stay
    # missing, and days with missing demand, solar or wind are dropped by daily().
    # Days that report only wind and solar (India from 2024) have no split at all: they stay
    # missing, or every other source would read as zero.
    supply = [c for c in C.CATEGORIES if c in w]
    present = w[supply].notna().groupby(w["date"]).transform("sum")
    split_day = w[[c for c in supply if c not in ("wind", "solar")]].notna().any(axis=1)
    split_day = split_day.groupby(w["date"]).transform("any").to_numpy()[:, None]
    w[supply] = w[supply].mask((present == 0) & split_day, 0.0)
    w["net_load"] = w["demand"] - w["solar"] - w["wind"]
    return w


def complete_days(w: pd.DataFrame, min_hours: int = 23) -> pd.DataFrame:
    n = w.groupby("date")["hour"].nunique()
    ok = n[n >= min_hours].index
    return w[w["date"].isin(ok)]


def in_window(w: pd.DataFrame, start, end) -> pd.DataFrame:
    return w[(w["date"] >= start) & (w["date"] <= end)]


def typical_day(w: pd.DataFrame) -> pd.DataFrame:
    cols = [c for c in w.columns if c not in ("ts_utc", "ts_local", "date", "hour")]
    t = w.groupby("hour")[cols].mean()
    q = w.groupby("hour")["net_load"].quantile([0.1, 0.9]).unstack()
    t["net_load_p10"], t["net_load_p90"] = q[0.1], q[0.9]
    t["n_days"] = w.groupby("hour")["date"].nunique()
    return t


def _one_day(d: pd.DataFrame) -> dict | None:
    d = d.sort_values("ts_utc")
    mid, eve = d[d["hour"].isin(MIDDAY)], d[d["hour"].isin(EVENING)]
    if mid.empty or eve.empty or d["net_load"].isna().any():
        return None
    lo, hi = mid["net_load"].idxmin(), eve["net_load"].idxmax()
    nl = d["net_load"].to_numpy()
    hours = d["hour"].to_numpy()
    t = ((d["ts_utc"] - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(hours=1)).to_numpy()  # UTC hours
    # Pair each hour with the value 3 real hours later, looked up by time, not by row: a missing
    # hour (DST day, data gap) must neither stretch a ramp nor hide a true 3-hour pair.
    at = dict(zip(t.tolist(), nl.tolist(), strict=True))
    ramps = [at[t[i] + 3] - nl[i] for i in range(len(nl)) if 12 <= hours[i] <= 20 and (t[i] + 3) in at]
    rec = {
        "date": d["date"].iloc[0],
        "mean_demand": d["demand"].mean(),
        "duck_depth": d.at[hi, "net_load"] - d.at[lo, "net_load"],
        "evening_ramp_3h": max(ramps) if ramps else math.nan,
        "hour_low": int(d.at[lo, "hour"]),
        "hour_peak": int(d.at[hi, "hour"]),
        "d_demand": d.at[hi, "demand"] - d.at[lo, "demand"],
        "d_solar": d.at[hi, "solar"] - d.at[lo, "solar"],
        "d_wind": d.at[hi, "wind"] - d.at[lo, "wind"],
    }
    explained = 0.0
    for c in DISPATCH:
        if c in d:
            v = d.at[hi, c] - d.at[lo, c]
            rec[f"d_{c}"] = v
            explained += 0.0 if pd.isna(v) else v
    rec["d_residual"] = rec["duck_depth"] - explained
    return rec


def daily(w: pd.DataFrame) -> pd.DataFrame:
    rows = [r for _, d in complete_days(w).groupby("date") if (r := _one_day(d))]
    return pd.DataFrame(rows)


def mix(w: pd.DataFrame, hours: list[int]) -> dict:
    """Share of demand met by each source over the given local hours (average day)."""
    s = w[w["hour"].isin(hours)]
    if s.empty:
        return {}
    dem = s["demand"].mean()
    out = {c: float(s[c].mean() / dem) for c in ["solar", "wind", *DISPATCH] if c in s}
    out["_demand_mw"] = float(dem)
    return out


def sunset_hours(dates, lat: float, lon: float, tz: str) -> pd.Series:
    """Local sunset (decimal hour) per date at a point, via pvlib (SPA)."""
    import pvlib

    idx = pd.DatetimeIndex(pd.to_datetime(sorted(set(dates)))).tz_localize(tz)
    ss = pvlib.solarposition.sun_rise_set_transit_spa(idx + pd.Timedelta(hours=12), lat, lon)["sunset"]
    local = ss.dt.tz_convert(tz)
    return pd.Series((local.dt.hour + local.dt.minute / 60).to_numpy(), index=[d.date() for d in idx])


def after_sunset_mix(w: pd.DataFrame, grid: C.Grid, n_hours: int = 3) -> dict:
    ss = sunset_hours(w["date"].unique(), grid.sun_lat, grid.sun_lon, grid.tz)
    first = w["date"].map(lambda d: math.ceil(ss.get(d, np.nan)) if d in ss else np.nan)
    sel = w[(w["hour"] >= first) & (w["hour"] < first + n_hours)]
    out = mix(sel, list(range(24)))
    out["_mean_sunset_local"] = float(ss.mean())
    return out


def emission_intensity_by_hour(typ: pd.DataFrame, ef: dict[str, float]) -> pd.Series:
    """gCO2e/kWh of local generation by hour (storage and imports excluded)."""
    gen = [c for c in ef if c in typ]
    num = sum(typ[c].clip(lower=0) * ef[c] for c in gen)
    den = sum(typ[c].clip(lower=0) for c in gen)
    return num / den


def build() -> dict:
    guard("metrics")
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("typical_*.parquet"):  # every run rewrites them: no stale windows survive
        old.unlink()
    long = pd.read_parquet(C.PROCESSED / "hourly.parquet")
    efs = (
        json.loads((C.PROCESSED / "emission_factors.json").read_text())
        if (C.PROCESSED / "emission_factors.json").exists()
        else {}
    )
    summary: dict = {}
    for gkey in sorted(long["grid"].unique()):
        grid = C.GRIDS[gkey]
        w = wide(long, gkey)
        dly = daily(w)
        dly.to_parquet(OUT / f"daily_{gkey}.parquet", index=False)
        summary[gkey] = {}
        for win in C.WINDOWS.values():
            ww = complete_days(in_window(w, win.start, win.end))
            if ww["date"].nunique() < 20:
                continue
            typ = typical_day(ww)
            typ.to_parquet(OUT / f"typical_{gkey}_{win.key}.parquet")
            dd = dly[(dly["date"] >= win.start) & (dly["date"] <= win.end)]
            ef = efs.get(gkey, {})
            ei = emission_intensity_by_hour(typ, ef) if ef else pd.Series(dtype=float)
            split_cols = [c for c in dd.columns if c.startswith("d_")]
            summary[gkey][win.key] = {
                "n_days": int(ww["date"].nunique()),
                "mean_demand_mw": float(ww["demand"].mean()),
                "duck_depth_mw": float(dd["duck_depth"].mean()),
                "duck_depth_pct": float((dd["duck_depth"] / dd["mean_demand"]).mean() * 100),
                "evening_ramp_3h_mw": float(dd["evening_ramp_3h"].mean()),
                "evening_ramp_3h_pct": float((dd["evening_ramp_3h"] / dd["mean_demand"]).mean() * 100),
                "evening_ramp_3h_p90_mw": float(dd["evening_ramp_3h"].quantile(0.9)),
                "ramp_split_mw": {c[2:]: float(dd[c].mean()) for c in split_cols},
                "evening_mix_7_9pm": mix(ww, [19, 20]),
                "after_sunset_mix_3h": after_sunset_mix(ww, grid),
                "midday_mix_11_14": mix(ww, [11, 12, 13]),
                "emissions_g_per_kwh": {str(h): float(v) for h, v in ei.items()} if len(ei) else {},
            }
    (C.PROCESSED / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    log.info("metrics summary written for %s", list(summary))
    return summary
