"""Brazil month by month: complete months only, a split that closes, storage weighted by size."""

from datetime import date

import pandas as pd
import pytest

from pipeline import seasons


def _daily(last: str = "2023-03-15") -> pd.DataFrame:
    days = pd.date_range("2023-01-01", last, freq="D")
    d = pd.DataFrame({"date": days.date})
    d["d_hydro"] = 20_000.0
    d["d_thermal_mixed"] = 1_000.0
    d["d_imports_net"] = -500.0
    d["d_residual"] = 1.0
    d["duck_depth"] = 20_000.0 + 1_000.0 - 500.0 + 1.0
    d["d_wind"], d["d_solar"], d["d_demand"] = 3_000.0, -25_000.0, -1_499.0
    return d


def test_only_complete_months_count():
    m = seasons.monthly(_daily())
    assert [str(p) for p in m.index] == ["2023-01", "2023-02"]  # March runs only to the 15th
    assert m.loc["2023-01", "climb"] == pytest.approx(20.501)
    assert m.loc["2023-01", "hydro_share"] == pytest.approx(20 / 20.501)
    assert m.loc["2023-01", "solar_fall"] == pytest.approx(25.0)


def test_a_split_that_does_not_close_stops_the_stage():
    d = _daily()
    d.loc[d["date"] == date(2023, 1, 5), "d_hydro"] += 5_000.0 * 31  # one day far off moves the mean 5 GW
    with pytest.raises(ValueError, match="does not close"):
        seasons.monthly(d)


def test_storage_is_weighted_by_reservoir_size():
    rows = []
    for day in (date(2023, 1, 1), date(2023, 1, 2)):
        for sub, stored, mx in (("N", 10, 100), ("NE", 0, 100), ("SE", 900, 1000), ("S", 50, 100)):
            rows.append({"subsystem": sub, "date": day, "stored_mwmonth": stored, "max_mwmonth": mx})
    rows.append({"subsystem": "SE", "date": date(2023, 1, 3), "stored_mwmonth": 0, "max_mwmonth": 1000})
    s = seasons.storage_pct(pd.DataFrame(rows))
    # 960 / 1300, not the mean of the four percentages (37.5); 3 January lacks three subsystems
    assert s.loc["2023-01"] == pytest.approx(100 * 960 / 1300)
