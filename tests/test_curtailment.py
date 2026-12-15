"""ONS curtailment ("constrained-off"): the cut, the hourly aggregation and the timing check."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from pipeline import curtailment as cu


def half_hours(rows):
    d = pd.DataFrame(
        rows, columns=["id_ons", "subsystem", "ts_local", "verified", "reference", "reason", "gnra"]
    )
    d["ts_local"] = pd.to_datetime(d["ts_local"])
    d["reason"] = d["reason"].astype("string")
    return cu.add_cut(d)


def test_cut_only_where_ons_set_a_limit():
    d = half_hours(
        [
            # limited for surplus: reference above output
            ("A", "NE", "2026-01-05 12:00", 60.0, 100.0, "ENE", 40.0),
            # no limit: a shortfall is weather or the plant, not curtailment
            ("A", "NE", "2026-01-05 12:30", 60.0, 100.0, None, None),
            # limited, but output above the reference: no negative cut
            ("B", "NE", "2026-01-05 12:00", 90.0, 80.0, "REL", 0.0),
            ("B", "NE", "2026-01-05 12:30", 50.0, 80.0, "CNF", 30.0),
        ]
    )
    assert d["cut"].tolist() == [40.0, 0.0, 0.0, 30.0]
    assert d["cut_ENE"].sum() == 40.0 and d["cut_CNF"].sum() == 30.0 and d["cut_REL"].sum() == 0.0
    c = cu.checks(d)
    assert c["gnra_minus_cut_max_abs_mw"] == 0.0
    assert c["plants_or_groups"] == 2
    assert c["reason_counts"] == {"ENE": 1, "REL": 1, "CNF": 1}


def test_hourly_sums_plants_then_averages_the_two_half_hours():
    d = half_hours(
        [
            ("A", "NE", "2026-01-05 12:00", 60.0, 100.0, "ENE", 40.0),
            ("B", "NE", "2026-01-05 12:00", 20.0, 20.0, None, None),
            ("A", "NE", "2026-01-05 12:30", 100.0, 100.0, None, None),
            ("B", "NE", "2026-01-05 12:30", 0.0, 20.0, "REL", 20.0),
            ("A", "NE", "2026-01-05 13:00", 50.0, 50.0, None, None),  # next hour
        ]
    )
    h = cu.hourly(d, "solar")
    noon = h[h["ts_local"] == pd.Timestamp("2026-01-05 12:00")].iloc[0]
    # Half-hour sums: verified 80 then 100; cut 40 then 20. Hour means: 90 and 30 MW.
    assert noon["verified"] == pytest.approx(90.0)
    assert noon["cut"] == pytest.approx(30.0)
    assert noon["cut_ENE"] == pytest.approx(20.0) and noon["cut_REL"] == pytest.approx(10.0)
    assert noon["potential"] == pytest.approx(120.0)
    assert noon["n_halfhours"] == 2
    one = h[h["ts_local"] == pd.Timestamp("2026-01-05 13:00")].iloc[0]
    assert one["n_halfhours"] == 1


def test_window_shares_are_energy_weighted():
    ts = pd.date_range("2026-01-01", "2026-01-02 23:00", freq="h")
    rows = []
    for t in ts:
        sun = max(0.0, 1 - abs(t.hour - 12) / 6)
        rows.append(("solar", "NE", t, 100 * sun, 50 * sun if t.hour in (11, 12) else 0.0))
        rows.append(("wind", "NE", t, 200.0, 0.0))
    h = pd.DataFrame(rows, columns=["kind", "subsystem", "ts_local", "verified", "cut"])
    for r in cu.REASONS:
        h[f"cut_{r}"] = h["cut"] if r == "ENE" else 0.0
    h["potential"] = h["verified"] + h["cut"]
    h["n_halfhours"] = 2
    w = cu.window(h, date(2026, 1, 1), date(2026, 1, 2))
    sol = h[h["kind"] == "solar"]
    assert w["solar"]["share_cut"] == pytest.approx(sol["cut"].sum() / sol["potential"].sum(), abs=1e-4)
    assert w["wind"]["share_cut"] == 0.0
    assert w["wind"]["cut_by_reason_share"]["ENE"] is None  # no cut: no shares, not NaN
    assert w["both"]["cut_by_reason_share"]["ENE"] == 1.0
    assert w["both"]["peak_cut_hour"] == 12
    assert w["days"] == 2


def test_timing_check_finds_start_stamps():
    """Plants stamped at the start of each half-hour match an hour-start balance; read as
    end stamps they would sit half an hour early."""
    days = pd.date_range("2026-01-01", periods=40, freq="D")
    hh = pd.date_range(days[0], days[-1] + pd.Timedelta(hours=23, minutes=30), freq="30min")

    def sun(t):  # output over [t, t + 30 min), peaking at 12:00
        mid = t.hour + t.minute / 60 + 0.25
        return max(0.0, np.cos((mid - 12) / 12 * np.pi)) ** 2

    d = pd.DataFrame({"subsystem": "NE", "ts_local": hh, "reference": [100 * sun(t) for t in hh]})
    hours = pd.date_range(days[0], days[-1] + pd.Timedelta(hours=23), freq="h")
    bal = pd.DataFrame(
        {
            "subsystem": "NE",
            "ts_local": hours,
            "solar": [50 * (sun(t) + sun(t + pd.Timedelta(minutes=30))) for t in hours],
        }
    )
    t = cu.timing(d, bal)
    assert t["stamps_mark"] == "start"
    assert abs(t["start"]["centroid_minus_balance_min"]) < 1
    assert t["end"]["centroid_minus_balance_min"] == pytest.approx(-30, abs=1)


def test_reference_source_checks_groups_and_weights_origins():
    ts = pd.to_datetime(["2026-06-01 12:00", "2026-06-01 12:30"])
    det = pd.DataFrame(
        {
            "group": ["G1", "G1", "G1", "G1"],
            "ts_local": [ts[0], ts[0], ts[1], ts[1]],
            "estimate": [30.0, 60.0, 0.0, 10.0],
            "origin": pd.array(
                ["Irradiância", "Irradiância", "Irradiância", "Períodos Anteriores"], dtype="string"
            ),
        }
    )
    tm = pd.DataFrame(
        {"id_ons": ["G1", "G1", "P9"], "ts_local": [ts[0], ts[1], ts[0]], "reference": [90.0, 10.0, 100.0]}
    )
    r = cu.reference_source(det, tm)
    assert r["matched_rows"] == 2
    assert r["max_abs_diff_mw"] == 0.0 and r["share_rows_within_1mw"] == 1.0
    assert r["share_of_reference_in_matched_groups"] == 0.5  # P9 has no detail rows
    # energy-weighted, zero estimates ignored: 90 from irradiance, 10 from past output
    assert r["share_of_estimate_by_origin"] == {"Irradiância": 0.9, "Períodos Anteriores": 0.1}


def test_gnra_without_a_reason_is_kept_apart_from_the_match():
    d = half_hours(
        [
            ("A", "NE", "2026-01-05 12:00", 60.0, 100.0, "ENE", 40.0),
            # ONS gives a GNRa but no reason: we count no cut (DATA_ISSUES 21)
            ("C", "NE", "2026-01-05 12:00", 10.0, 50.0, None, 40.0),
        ]
    )
    c = cu.checks(d)
    assert c["gnra_rows_not_limited"] == 1
    assert c["gnra_minus_cut_max_abs_mw"] == 40.0
    assert c["gnra_minus_cut_max_abs_mw_where_limited"] == 0.0
