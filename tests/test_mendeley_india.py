"""India's NLDC SCADA files: tags found by name, dropouts and stuck tags handled, the
hourly workbook checked."""

import numpy as np
import pandas as pd
import pytest

from pipeline.sources import mendeley_india as mi

BASE = {
    "TOTAL_THM_ONLY|P": 150_000.0,
    "TOTAL_NLDC_HYD|P": 20_000.0,
    "TOTAL_NLDC_GAS|P": 5_000.0,
    "TOTAL_NLDC_NPC|P": 6_000.0,
    "ALL_INDIA_WIND|P": 8_000.0,
    "ALL_IND_SOLAR|P": 30_000.0,
    "NLDC_DEMAND|P": 210_000.0,
}


def raw_sheet(hours=2, order=None, dropout=None, stuck=None):
    """A Sheet1 as read with header=None: row 0 tag ids, row 1 names, then 10-second readings.
    Each series drifts a little, so only `stuck` creates identical consecutive readings."""
    names = order or list(BASE)
    n = hours * mi.SAMPLES_PER_HOUR
    t = pd.date_range("2023-06-01", periods=n, freq="10s")
    cols = {}
    for k in names:
        v = BASE[k] + np.arange(n) * 0.01
        if dropout is not None:
            v[dropout] = 0.0  # the whole feed drops out
        if stuck is not None and k == "TOTAL_NLDC_HYD|P":
            v[stuck] = 0.0
        cols[k] = v
    body = pd.DataFrame({"Time": t.astype(object), **cols})
    head = pd.DataFrame(
        [["Time", *[f"SCADA/ANALOG/{i}" for i in range(len(names))]], [np.nan, *names]], columns=body.columns
    )
    raw = pd.concat([head, body], ignore_index=True)
    raw.columns = range(raw.shape[1])
    return raw


def test_columns_are_found_by_tag_name_not_position():
    shuffled = list(reversed(BASE))
    h, q = mi.scada_to_hourly(raw_sheet(order=shuffled))
    assert len(h) == 2
    assert h["coal"].iloc[0] == pytest.approx(150_000, abs=5)
    assert h["demand"].iloc[0] == pytest.approx(210_000, abs=5)
    assert h.index[0] == pd.Timestamp("2023-06-01 00:00")
    assert q["hours_kept"] == 2


def test_a_short_dropout_moves_the_mean_but_not_the_hourly_value():
    h, q = mi.scada_to_hourly(raw_sheet(dropout=slice(400, 410)))  # 100 seconds in hour 2
    assert h["coal"].iloc[1] == pytest.approx(150_000, abs=10)
    assert q["hours_with_mean_median_gap_over_1gw"]["coal"] == 1  # 150 GW x 10/360 = 4.2 GW


def test_a_stuck_tag_is_removed_and_its_hour_left_missing():
    h, q = mi.scada_to_hourly(raw_sheet(stuck=slice(0, 200)))  # 33 minutes of identical zeros
    assert q["stuck_readings_removed"]["hydro"] == 200
    assert np.isnan(h["hydro"].iloc[0])  # 160 of 360 readings left: under 90%
    assert h["hydro"].iloc[1] == pytest.approx(20_000, abs=10)
    assert h["coal"].notna().all()


def test_a_missing_tag_fails_loudly():
    order = [k for k in BASE if k != "TOTAL_NLDC_GAS|P"]
    with pytest.raises(ValueError, match="TOTAL_NLDC_GAS"):
        mi.scada_to_hourly(raw_sheet(order=order))


def test_hourly_workbook_counts_gaps_and_duplicates():
    stamps = ["01-01-2024 00:00:00", "01-01-2024 01:00:00", "01-01-2024 01:00:00", "01-01-2024 03:00:00"]
    raw = pd.DataFrame(
        {
            "Timestamp": stamps,
            "Demand (MW)": [140_000.0] * 4,
            "Wind (MW)": [9_000.0] * 4,
            "Solar (MW)": [20.0] * 4,
            "Total Generation (MW)": [141_000.0] * 4,
        }
    )
    h, q = mi.hourly_report(raw)
    assert q["duplicate_stamps"] == 1
    assert q["missing_hours"] == 1  # 02:00
    assert len(h) == 3
    assert h.index[0] == pd.Timestamp("2024-01-01 00:00")  # day first


def test_hourly_workbook_with_other_columns_is_rejected():
    raw = pd.DataFrame({"Timestamp": ["01-01-2024 00:00:00"], "Demand": [1.0]})
    with pytest.raises(ValueError, match="unexpected columns"):
        mi.hourly_report(raw)
