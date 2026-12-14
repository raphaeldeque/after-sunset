"""Brazil month by month: the evening climb, what met it, and the water in the reservoirs.

The site's comparisons use January to June: the months of Ember's report, and the only months
India's measured data covers. In Brazil those months end the wet season and start the dry one,
so a half-year can hide the season. This module averages each day's evening climb and its split
by source (metrics.py, daily_BR) over every complete month, and adds the energy stored in ONS's
reservoirs (EAR, whole grid, % of the maximum). The seasons then come from measured storage,
not from a calendar.

The split closes: on every day the climb in net load equals the change in hydro, thermal and
net imports between the midday low and the evening peak, plus a closure residual. Wind and
solar are inside net load, so their changes are reported beside the climb, not inside it.

Output: data/processed/br_monthly.csv (one row per month) and br_monthly.json (summary).
"""

from __future__ import annotations

import json
import logging

import pandas as pd

from . import config as C
from .resources import guard

log = logging.getLogger("after_sunset.seasons")
SPLIT = {"d_hydro": "hydro", "d_thermal_mixed": "thermal", "d_imports_net": "imports"}
FIRST_HALF = (1, 2, 3, 4, 5, 6)
JUL_NOV = (7, 8, 9, 10, 11)  # December 2026 is not complete, so every year compares July-November
CLOSURE_GW = 0.05


def monthly(daily: pd.DataFrame, min_days: int = 20) -> pd.DataFrame:
    """Monthly means of the daily metrics, GW. A month counts when the data runs to its last day
    and at least `min_days` of its days are complete."""
    d = daily.copy()
    d["date"] = pd.to_datetime(d["date"])
    g = d.groupby(d["date"].dt.to_period("M"))
    m = pd.DataFrame(
        {
            "days": g.size(),
            "climb": g["duck_depth"].mean(),
            **{name: g[col].mean() for col, name in SPLIT.items()},
            "residual": g["d_residual"].mean(),
            "wind_rise": g["d_wind"].mean(),
            "solar_fall": -g["d_solar"].mean(),
            "demand_rise": g["d_demand"].mean(),
        }
    )
    ends = m.index.to_timestamp(how="end").normalize()
    m = m[(ends <= d["date"].max()) & (m["days"] >= min_days)].copy()
    gw = [c for c in m.columns if c != "days"]
    m[gw] = m[gw] / 1000.0
    gap = (m[list(SPLIT.values())].sum(axis=1) + m["residual"] - m["climb"]).abs()
    if (gap > CLOSURE_GW).any():
        raise ValueError(f"climb split does not close: {gap[gap > CLOSURE_GW].round(3).to_dict()}")
    m["hydro_share"] = m["hydro"] / m["climb"]
    m["thermal_share"] = m["thermal"] / m["climb"]
    return m


def storage_pct(ear: pd.DataFrame) -> pd.Series:
    """Whole-grid stored energy by month, % of the maximum: stored energy summed over the four
    subsystems over their summed maxima (a mean of percentages would overweight small ones).
    Days without all four subsystems are left out."""
    e = ear[ear["subsystem"].isin(["N", "NE", "SE", "S"])]
    full = e.groupby("date")["subsystem"].nunique() == 4
    e = e[e["date"].isin(full[full].index)]
    tot = e.groupby("date")[["stored_mwmonth", "max_mwmonth"]].sum()
    pct = 100 * tot["stored_mwmonth"] / tot["max_mwmonth"]
    pct.index = pd.to_datetime(pct.index)
    return pct.groupby(pct.index.to_period("M")).mean()


def summarise(m: pd.DataFrame) -> dict:
    """The numbers the text quotes, each tied to a month or a set of months."""
    out: dict = {"by_year": {}}
    for y in sorted({p.year for p in m.index}):
        a = m[(m.index.year == y) & m.index.month.isin(FIRST_HALF)]
        b = m[(m.index.year == y) & m.index.month.isin(JUL_NOV)]
        if len(a) == len(FIRST_HALF) and len(b) == len(JUL_NOV):
            out["by_year"][str(y)] = {
                "climb_jan_jun": round(a["climb"].mean(), 2),
                "climb_jul_nov": round(b["climb"].mean(), 2),
                "thermal_share_jan_jun": round(a["thermal"].sum() / a["climb"].sum(), 4),
                "thermal_share_jul_nov": round(b["thermal"].sum() / b["climb"].sum(), 4),
                "wind_rise_jan_jun": round(a["wind_rise"].mean(), 2),
                "wind_rise_jul_nov": round(b["wind_rise"].mean(), 2),
                "storage_jan_jun": round(a["storage_pct"].mean(), 1),
                "storage_jul_nov": round(b["storage_pct"].mean(), 1),
            }
    lo = m["hydro_share"].idxmin()
    hi = m["thermal_share"].idxmax()
    smin = m["storage_pct"].idxmin()
    out |= {
        "months": len(m),
        "first": str(m.index.min()),
        "last": str(m.index.max()),
        "hydro_share_min": {"month": str(lo), "share": round(m.loc[lo, "hydro_share"], 4)},
        "hydro_share_min_excluding_that_month": round(m["hydro_share"].drop(lo).min(), 4),
        "thermal_share_max": {
            "month": str(hi),
            "share": round(m.loc[hi, "thermal_share"], 4),
            "thermal_gw": round(m.loc[hi, "thermal"], 2),
            "storage_pct": round(m.loc[hi, "storage_pct"], 1),
        },
        "storage_min": {"month": str(smin), "pct": round(m.loc[smin, "storage_pct"], 1)},
    }
    return out


def build() -> dict:
    from .sources import ons

    guard("seasons")
    daily = pd.read_parquet(C.PROCESSED / "metrics" / "daily_BR.parquet")
    m = monthly(daily)
    years = sorted({p.year for p in m.index})
    ons.download_ear(years)
    m["storage_pct"] = storage_pct(ons.load_ear(years)).reindex(m.index)
    if m["storage_pct"].isna().any():
        raise ValueError(f"no reservoir data for {list(m.index[m['storage_pct'].isna()].astype(str))}")
    out = summarise(m)
    out["source"] = {
        "climb": "ONS hourly balance (CC BY 4.0), via metrics.py daily_BR",
        "storage": "ONS, EAR diário por subsistema (CC BY 4.0), whole grid",
    }
    t = m.reset_index(names="month")
    t["month"] = t["month"].astype(str)
    t.round(4).to_csv(C.PROCESSED / "br_monthly.csv", index=False)
    (C.PROCESSED / "br_monthly.json").write_text(json.dumps(out, indent=1))
    log.info(
        "Brazil by month: %d months; lowest hydro share %s; most thermal %s",
        out["months"],
        out["hydro_share_min"],
        out["thermal_share_max"],
    )
    return out


if __name__ == "__main__":  # pragma: no cover
    print(json.dumps(build(), indent=1))
