"""Brazil by subsystem: what the national average day hides.

ONS publishes its hourly balance for each subsystem (North, Northeast, Southeast/Centre-West,
South) and for the whole grid (SIN). For each window this module computes:

* each subsystem's average day (mean by local hour, over days complete in all five series);
* the national evening climb of net load (SIN average day: lowest hour 9:00-15:59 to highest
  hour 16:00-23:59), split by subsystem and by source. Net load adds up across subsystems, so
  the four shares sum to 100% up to a closure gap, which is reported;
* where ONS's rooftop estimate by area (load API, "MMGD") exceeds the solar in the hourly
  balance for the same subsystem (DATA_ISSUES.md issue 19), and how much each subsystem's
  balance solar stepped up when ONS began adding the estimate (29 Apr 2023, issue 4).

The average day is used here, not the mean of each day's own climb (the national headline),
because only averages add up across subsystems. So the national climb here is a little smaller.

Interchange in the balance is generation minus load (+ = export). For the SIN it is the
exchange with neighbouring countries; between subsystems the flows cancel.

Output: data/processed/br_regions.json
"""

from __future__ import annotations

import json
import logging
from datetime import date

import pandas as pd

from . import config as C
from .resources import guard

log = logging.getLogger("after_sunset.regions")
SUBS = ["N", "NE", "SE", "S"]
NAMES = {
    "N": "North",
    "NE": "Northeast",
    "SE": "Southeast/Centre-West",
    "S": "South",
    "SIN": "Brazil (SIN)",
}
COLS = ["demand", "hydro", "thermal_mixed", "wind", "solar", "interchange"]
MIDDAY, EVENING = slice(9, 15), slice(16, 23)  # inclusive hour labels, as in metrics.py
MMGD_START = date(2023, 4, 29)  # ONS adds its rooftop estimate to load and solar (issue 4)
STEP_BEFORE = (date(2023, 4, 15), date(2023, 4, 28))
STEP_AFTER = (date(2023, 5, 1), date(2023, 5, 14))
STEP_HOURS = [11, 12, 13]
BELOW_MW = -100.0  # rooftop estimate above all balance solar by more than 0.1 GW


def balance(years: list[int]) -> pd.DataFrame:
    """Hourly balance for the four subsystems and the SIN, complete days only."""
    from .sources import ons

    b = ons.load_balanco(years)
    b["subsystem"] = b["subsystem"].str.strip()
    b = b[b["subsystem"].isin([*SUBS, "SIN"])].dropna(subset=COLS).copy()
    b["date"] = b["ts_local"].dt.date
    b["hour"] = b["ts_local"].dt.hour
    rows = b.groupby("date")["hour"].size()
    full = rows[rows == 24 * (len(SUBS) + 1)].index  # 24 hours in each of the five series
    b = b[b["date"].isin(full)].copy()
    b["net"] = b["demand"] - b["wind"] - b["solar"]
    return b.reset_index(drop=True)


def rooftop_by_subsystem() -> pd.DataFrame:
    """ONS's rooftop estimate (MMGD) and total load (incl. MMGD) per subsystem and local hour,
    from the load API.

    The API's half-hours are labelled by their end (harmonise.py): shift back 30 minutes,
    then floor, so 12:30 and 13:00 both belong to hour 12. Area "SECO" is subsystem SE.
    """
    from .sources import ons

    c = ons.load_carga()
    if c.empty:
        return pd.DataFrame(columns=["subsystem", "ts_local", "rooftop", "load_global"])
    c["hour_utc"] = (c["ts_utc"] - pd.Timedelta(minutes=30)).dt.floor("h")
    g = c.groupby(["cod_areacarga", "hour_utc"])[["val_cargammgd", "val_cargaglobal"]].mean().reset_index()
    g["ts_local"] = g["hour_utc"].dt.tz_convert(ons.TZ).dt.tz_localize(None)
    g["subsystem"] = g["cod_areacarga"].replace({"SECO": "SE"})
    return g[["subsystem", "ts_local", "val_cargammgd", "val_cargaglobal"]].rename(
        columns={"val_cargammgd": "rooftop", "val_cargaglobal": "load_global"}
    )


def average_day(b: pd.DataFrame, start: date, end: date) -> pd.DataFrame:
    s = b[(b["date"] >= start) & (b["date"] <= end)]
    t = s.groupby(["subsystem", "hour"])[[*COLS, "net"]].mean()
    t.attrs["n_days"] = int(s["date"].nunique())
    return t


def climb_split(t: pd.DataFrame) -> dict:
    """Split the SIN's average-day climb by subsystem and source, at the SIN's own hours.

    For each subsystem, load = generation - interchange, so the change in net load between
    the two hours equals hydro + thermal + imports (- interchange), up to rounding in ONS's data.
    """
    sin = t.loc["SIN"]
    lo = int(sin.loc[MIDDAY, "net"].idxmin())
    hi = int(sin.loc[EVENING, "net"].idxmax())
    climb = float(sin.at[hi, "net"] - sin.at[lo, "net"])
    out: dict = {"hour_low": lo, "hour_peak": hi, "climb_mw": round(climb, 1), "regions": {}}
    for s in [*SUBS, "SIN"]:
        x = t.loc[s]
        d = x.loc[hi] - x.loc[lo]
        explained = d["hydro"] + d["thermal_mixed"] - d["interchange"]
        out["regions"][s] = {
            "name": NAMES[s],
            "share_of_climb": round(float(d["net"] / climb), 4),
            "d_net_mw": round(float(d["net"]), 1),
            "d_demand_mw": round(float(d["demand"]), 1),
            "d_wind_mw": round(float(d["wind"]), 1),
            "d_solar_mw": round(float(d["solar"]), 1),
            "d_hydro_mw": round(float(d["hydro"]), 1),
            "d_thermal_mw": round(float(d["thermal_mixed"]), 1),
            "d_imports_mw": round(float(-d["interchange"]), 1),
            "d_residual_mw": round(float(d["net"] - explained), 1),
            "net_low_mw": round(float(x.at[lo, "net"]), 1),
            "net_peak_mw": round(float(x.at[hi, "net"]), 1),
            "exports_low_mw": round(float(x.at[lo, "interchange"]), 1),
            "exports_peak_mw": round(float(x.at[hi, "interchange"]), 1),
            "own_climb_mw": round(float(x.loc[EVENING, "net"].max() - x.loc[MIDDAY, "net"].min()), 1),
            "mean_demand_mw": round(float(x["demand"].mean()), 1),
        }
    parts = sum(out["regions"][s]["d_net_mw"] for s in SUBS)
    out["closure_mw"] = round(parts - climb, 1)
    return out


def additivity(t: pd.DataFrame) -> dict:
    """Largest gap, over the 24 hours of the average day, between the four subsystems' sum
    and the SIN, per column (MW)."""
    parts = t.loc[SUBS].groupby(level="hour").sum()
    gap = (parts - t.loc["SIN"]).abs().max()
    return {c: round(float(gap[c]), 1) for c in COLS}


def rooftop_check(b: pd.DataFrame, roof: pd.DataFrame, start: date, end: date) -> dict:
    """Large-plant solar implied by the two ONS datasets: balance solar minus rooftop estimate.

    Negative values cannot be physical: the rooftop estimate would exceed all solar the
    balance reports for that subsystem.
    """
    x = b[(b["date"] >= start) & (b["date"] <= end) & b["subsystem"].isin(SUBS)]
    x = x.merge(roof, on=["subsystem", "ts_local"], how="inner")
    if x.empty:
        return {}
    x["implied_large_plants"] = x["solar"] - x["rooftop"]
    out = {}
    for s, g in x.groupby("subsystem"):
        noon = g[g["hour"] == 12]
        mid = g[g["hour"].between(MIDDAY.start, MIDDAY.stop)]
        out[s] = {
            "name": NAMES[s],
            "noon_balance_solar_mw": round(float(noon["solar"].mean()), 1),
            "noon_rooftop_estimate_mw": round(float(noon["rooftop"].mean()), 1),
            "noon_implied_large_plants_mw": round(float(noon["implied_large_plants"].mean()), 1),
            "share_midday_hours_below_minus_0_1_gw": round(
                float((mid["implied_large_plants"] < BELOW_MW).mean()), 3
            ),
            "midday_hours": len(mid),
        }
    noon = x[x["hour"] == 12].groupby("ts_local")[["solar", "rooftop"]].sum()
    out["SIN_from_subsystems"] = {
        "noon_balance_solar_mw": round(float(noon["solar"].mean()), 1),
        "noon_rooftop_estimate_mw": round(float(noon["rooftop"].mean()), 1),
        "noon_implied_large_plants_mw": round(float((noon["solar"] - noon["rooftop"]).mean()), 1),
    }
    return out


def rooftop_step(b: pd.DataFrame, roof: pd.DataFrame) -> dict:
    """How much each subsystem's balance solar rose across 29 Apr 2023, against the rooftop
    estimate the load API gives for it. If ONS added its estimate to a subsystem's solar,
    the step should be close to that estimate (weather moves both fortnights a little)."""
    h = b[b["hour"].isin(STEP_HOURS) & b["subsystem"].isin(SUBS)]

    def mean(d0: date, d1: date) -> pd.Series:
        return h[(h["date"] >= d0) & (h["date"] <= d1)].groupby("subsystem")["solar"].mean()

    before, after = mean(*STEP_BEFORE), mean(*STEP_AFTER)
    r = roof[roof["ts_local"].dt.hour.isin(STEP_HOURS)]
    r = r[(r["ts_local"].dt.date >= STEP_AFTER[0]) & (r["ts_local"].dt.date <= STEP_AFTER[1])]
    est = r.groupby("subsystem")["rooftop"].mean()
    out = {
        "hours": "11:00-13:59",
        "before": [str(d) for d in STEP_BEFORE],
        "after": [str(d) for d in STEP_AFTER],
    }
    for s in SUBS:
        if s in before and s in after and s in est:
            step = float(after[s] - before[s])
            out[s] = {
                "name": NAMES[s],
                "solar_before_mw": round(float(before[s]), 1),
                "solar_after_mw": round(float(after[s]), 1),
                "step_mw": round(step, 1),
                "rooftop_estimate_mw": round(float(est[s]), 1),
                "step_over_estimate": round(step / float(est[s]), 2) if est[s] > 0 else None,
            }
    return out


def build() -> dict:
    guard("regions")
    years = sorted({w.start.year for w in C.WINDOWS.values()} | {w.end.year for w in C.WINDOWS.values()})
    b = balance(years)
    roof = rooftop_by_subsystem()
    out: dict = {"windows": {}, "additivity_mw": {}, "rooftop": {}}
    for w in C.WINDOWS.values():
        t = average_day(b, w.start, w.end)
        if t.attrs["n_days"] < 20:
            continue
        split = climb_split(t)
        split["n_days"] = t.attrs["n_days"]
        split["label"] = w.label
        out["windows"][w.key] = split
        out["additivity_mw"][w.key] = additivity(t)
        rc = rooftop_check(b, roof, max(w.start, STEP_AFTER[0]), w.end)
        if rc:
            out["rooftop"][w.key] = rc
    out["rooftop_step_2023"] = rooftop_step(b, roof)
    (C.PROCESSED / "br_regions.json").write_text(json.dumps(out, indent=2, default=str))
    log.info("Brazil regions: %s", {k: v["climb_mw"] for k, v in out["windows"].items()})
    return out


if __name__ == "__main__":  # pragma: no cover
    print(json.dumps(build(), indent=1, default=str))
