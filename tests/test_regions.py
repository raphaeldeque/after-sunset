"""Brazil by subsystem: the split of the national climb adds up, and the rooftop check."""

from datetime import date

import pandas as pd
import pytest

from pipeline import regions as R


def average_day():
    """Four subsystems on a toy average day. Load = generation - interchange in each, and
    the SIN is their sum, as in ONS's balance. Low at 12:00, peak at 19:00."""
    rows = []
    spec = {  # (load at 12h, load at 19h, solar at 12h, hydro at 12h, hydro at 19h, export 12h, export 19h)
        "N": (6, 7, 1, 7, 15, 2, 8),
        "NE": (12, 14, 10, 2, 6, 0, -8),
        "SE": (40, 48, 15, 25, 47, -2, -1),
        "S": (12, 14, 3, 7, 13, -2, -1),
    }
    for s, (l12, l19, sol, h12, h19, e12, e19) in spec.items():
        for h in range(24):
            noon = h == 12
            load = l12 if noon else l19
            solar = sol if noon else 0.0
            hydro = h12 if noon else h19
            exp = e12 if noon else e19
            thermal = load + exp - hydro - solar  # closes the balance
            rows.append(
                {
                    "subsystem": s,
                    "hour": h,
                    "demand": load,
                    "hydro": hydro,
                    "thermal_mixed": thermal,
                    "wind": 0.0,
                    "solar": solar,
                    "interchange": exp,
                }
            )
    t = pd.DataFrame(rows)
    sin = t.groupby("hour")[R.COLS].sum().reset_index().assign(subsystem="SIN")
    t = pd.concat([t, sin], ignore_index=True)
    t["net"] = t["demand"] - t["wind"] - t["solar"]
    return t.set_index(["subsystem", "hour"]).sort_index()


def test_shares_of_the_national_climb_add_up_and_balance_closes():
    out = R.climb_split(average_day())
    assert (out["hour_low"], out["hour_peak"]) == (12, 16)  # flat evening: first hour of 16-23
    shares = [out["regions"][s]["share_of_climb"] for s in R.SUBS]
    assert sum(shares) == pytest.approx(1.0, abs=1e-3)
    assert out["closure_mw"] == pytest.approx(0.0, abs=0.2)
    for s in R.SUBS:
        r = out["regions"][s]
        assert r["d_residual_mw"] == pytest.approx(0.0, abs=0.2)
    n = out["regions"]["N"]
    assert n["d_imports_mw"] == pytest.approx(-6.0)  # exports rose from 2 to 8
    assert n["d_hydro_mw"] == pytest.approx(8.0)


def test_additivity_is_zero_when_sin_is_the_sum():
    gaps = R.additivity(average_day())
    assert max(gaps.values()) == pytest.approx(0.0)


def test_rooftop_check_reports_negative_implied_large_plant_solar():
    days = [date(2026, 1, d) for d in (5, 6)]
    rows, roof = [], []
    for d in days:
        for h in range(9, 16):
            ts = pd.Timestamp(d) + pd.Timedelta(hours=h)
            rows.append({"subsystem": "S", "date": d, "hour": h, "ts_local": ts, "solar": 4000.0})
            roof.append({"subsystem": "S", "ts_local": ts, "rooftop": 5000.0})
            rows.append({"subsystem": "NE", "date": d, "hour": h, "ts_local": ts, "solar": 9000.0})
            roof.append({"subsystem": "NE", "ts_local": ts, "rooftop": 5000.0})
    out = R.rooftop_check(pd.DataFrame(rows), pd.DataFrame(roof), days[0], days[-1])
    assert out["S"]["noon_implied_large_plants_mw"] == pytest.approx(-1000.0)
    assert out["S"]["share_midday_hours_below_minus_0_1_gw"] == pytest.approx(1.0)
    assert out["NE"]["share_midday_hours_below_minus_0_1_gw"] == pytest.approx(0.0)
    assert out["SIN_from_subsystems"]["noon_implied_large_plants_mw"] == pytest.approx(3000.0)
