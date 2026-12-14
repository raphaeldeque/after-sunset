"""Known-answer tests for the sunset metrics on synthetic days."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from pipeline import metrics as M


def synthetic(days=2, tz="America/Sao_Paulo"):
    """Demand flat at 100; solar a 6-18h bump peaking at 60 at noon; wind 0.
    Evening deficit met by hydro alone (supply balances exactly)."""
    rows = []
    for d in range(days):
        for h in range(24):
            solar = max(0.0, 60 * np.sin(np.pi * (h - 6) / 12)) if 6 <= h <= 18 else 0.0
            ts_local = pd.Timestamp(2026, 1, 1 + d, h)
            for cat, mw in (("demand", 100.0), ("solar", solar), ("wind", 0.0), ("hydro", 100.0 - solar)):
                rows.append(
                    {
                        "grid": "XX",
                        "ts_local": ts_local,
                        "ts_utc": ts_local.tz_localize(tz).tz_convert("UTC"),
                        "category": cat,
                        "mw": mw,
                    }
                )
    return pd.DataFrame(rows)


def test_net_load_and_duck_depth():
    w = M.wide(synthetic(), "XX")
    assert w["net_load"].min() == pytest.approx(40.0)  # noon: 100 - 60
    d = M.daily(w)
    assert len(d) == 2
    assert d["duck_depth"].iloc[0] == pytest.approx(60.0)  # 100 (evening) - 40 (noon)
    assert d["hour_low"].iloc[0] == 12


def test_ramp_split_closes_when_one_source_fills_the_gap():
    d = M.daily(M.wide(synthetic(), "XX")).iloc[0]
    assert d["d_hydro"] == pytest.approx(d["duck_depth"])
    assert d["d_residual"] == pytest.approx(0.0, abs=1e-9)


def test_evening_ramp_3h_is_largest_three_hour_rise():
    d = M.daily(M.wide(synthetic(), "XX")).iloc[0]
    sol = [max(0.0, 60 * np.sin(np.pi * (h - 6) / 12)) if 6 <= h <= 18 else 0.0 for h in range(24)]
    nl = [100 - s for s in sol]
    expected = max(nl[i + 3] - nl[i] for i in range(12, 21))
    assert d["evening_ramp_3h"] == pytest.approx(expected)


def test_mix_shares_sum_to_one_when_balance_closes():
    w = M.wide(synthetic(), "XX")
    m = M.mix(w, [19, 20])
    assert m["hydro"] == pytest.approx(1.0)
    assert m["solar"] == pytest.approx(0.0)


def test_incomplete_days_are_dropped():
    w = M.wide(synthetic(), "XX")
    w = w[~((w["date"] == date(2026, 1, 2)) & (w["hour"] < 5))]
    assert M.complete_days(w)["date"].nunique() == 1


def test_sunset_hours_reasonable_for_brasilia():
    ss = M.sunset_hours([date(2026, 6, 21), date(2026, 12, 21)], -15.8, -47.9, "America/Sao_Paulo")
    assert 17.3 < ss.iloc[0] < 18.0  # June solstice, ~17:5x
    assert 18.5 < ss.iloc[1] < 19.0  # December solstice, ~18:4x


def test_emission_intensity_weighted_by_generation():
    typ = pd.DataFrame({"coal": [100.0, 0.0], "solar": [0.0, 100.0]}, index=[20, 12])
    ei = M.emission_intensity_by_hour(typ, {"coal": 820.0, "solar": 48.0})
    assert ei.loc[20] == pytest.approx(820.0) and ei.loc[12] == pytest.approx(48.0)


def test_source_absent_all_day_counts_as_zero_but_gaps_stay_missing():
    long = synthetic(days=2)
    nuc = long[long["category"] == "demand"].assign(category="nuclear", mw=10.0)
    nuc.loc[nuc["ts_local"].dt.day == 2, "mw"] = np.nan  # day 2: plant closed, no values
    nuc.loc[nuc.index[3], "mw"] = np.nan  # day 1: one missing hour
    w = M.wide(pd.concat([long, nuc]), "XX")
    day1, day2 = w[w["ts_local"].dt.day == 1], w[w["ts_local"].dt.day == 2]
    assert (day2["nuclear"] == 0).all()
    assert day1["nuclear"].isna().sum() == 1


def test_three_hour_ramp_never_spans_a_missing_hour():
    """Demand steps from 100 to 200 at 17h. Net load = demand - solar.
    True 3-hour ramps: 15->18 = 200 - (100 - 60 sin(3pi/4)) = 142.43 is the largest.
    If 17h is missing, a row-based ramp would pair 14h with 19h (5 hours): 151.96. Must not."""
    long = synthetic(days=1)
    long.loc[(long["category"] == "demand") & (long["ts_local"].dt.hour >= 17), "mw"] = 200.0
    expected = 100 + 60 * np.sin(3 * np.pi / 4)
    d_all = M._one_day(M.wide(long, "XX"))
    d_gap = M._one_day(M.wide(long[long["ts_local"].dt.hour != 17], "XX"))
    assert d_all["evening_ramp_3h"] == pytest.approx(expected)
    assert d_gap["evening_ramp_3h"] == pytest.approx(expected)


def synthetic_local_day(day, tz):
    """The synthetic profile for one local calendar day, built from UTC hours as harmonise
    does, so a daylight-saving day has 23 or 25 rows."""
    start = pd.Timestamp(day).tz_localize(tz).tz_convert("UTC")
    end = (pd.Timestamp(day) + pd.Timedelta(days=1)).tz_localize(tz).tz_convert("UTC")
    rows = []
    for ts_utc in pd.date_range(start, end, freq="h", inclusive="left"):
        ts_local = ts_utc.tz_convert(tz).tz_localize(None)
        h = ts_local.hour
        solar = max(0.0, 60 * np.sin(np.pi * (h - 6) / 12)) if 6 <= h <= 18 else 0.0
        for cat, mw in (("demand", 100.0), ("solar", solar), ("wind", 0.0), ("hydro", 100.0 - solar)):
            rows.append({"grid": "XX", "ts_local": ts_local, "ts_utc": ts_utc, "category": cat, "mw": mw})
    return pd.DataFrame(rows)


def test_daylight_saving_days_are_kept_and_match_an_ordinary_day():
    """California 2026: 8 March has 23 local hours (2am is skipped), 1 November has 25 (1am
    twice). Both days must be kept, and give the same metrics as an ordinary day with the same
    local profile. A rule of exactly 24 hours a day would drop them."""
    tz = "America/Los_Angeles"
    days = [date(2026, 3, 7), date(2026, 3, 8), date(2026, 11, 1)]
    w = M.wide(pd.concat([synthetic_local_day(d, tz) for d in days], ignore_index=True), "XX")
    assert w.groupby("date").size().tolist() == [24, 23, 25]
    d = M.daily(w).set_index("date")
    assert list(d.index) == days
    for col in ("duck_depth", "evening_ramp_3h", "hour_low", "hour_peak"):
        assert d[col].nunique() == 1, col
    assert d["evening_ramp_3h"].iloc[0] == pytest.approx(60 * np.sin(3 * np.pi / 4))
    n_days = M.typical_day(w)["n_days"]
    assert n_days.loc[2] == 2 and n_days.loc[1] == 3  # 2am missing on 8 March only


def test_days_reporting_only_wind_and_solar_get_no_split():
    """India from 2024 reports demand, wind and solar only. Its other sources must stay
    missing on those days, not turn into zeros (which would fake a split)."""
    rows = []
    for d, cats in ((1, ("demand", "solar", "wind", "coal")), (2, ("demand", "solar", "wind"))):
        for h in range(24):
            ts = pd.Timestamp(2026, 1, d, h)
            for c in cats:
                mw = {"demand": 100.0, "solar": 10.0, "wind": 5.0, "coal": 85.0}[c]
                rows.append(
                    {"grid": "XX", "ts_local": ts, "ts_utc": ts.tz_localize("UTC"), "category": c, "mw": mw}
                )
    w = M.wide(pd.DataFrame(rows), "XX")
    assert (w.loc[w["date"] == date(2026, 1, 1), "coal"] == 85.0).all()
    assert w.loc[w["date"] == date(2026, 1, 2), "coal"].isna().all()
    assert (w["net_load"] == 85.0).all()
