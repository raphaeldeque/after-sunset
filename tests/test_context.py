"""The China paragraph's numbers: solar share, longitude span, solar noon on one clock."""

import pandas as pd
import pytest

from pipeline import context


def test_solar_noon_follows_longitude_on_one_clock():
    # On UTC+8 the 120th meridian has its sun highest at about noon on average over a year;
    # 15 degrees further west, about an hour later.
    assert context.mean_solar_noon(30.0, 120.0, "Asia/Shanghai", 2025) == pytest.approx(12.0, abs=2 / 60)
    assert context.mean_solar_noon(30.0, 105.0, "Asia/Shanghai", 2025) == pytest.approx(13.0, abs=2 / 60)
    assert context.hhmm(14.1667) == "14:10"


def test_solar_share_needs_a_full_year():
    months = pd.date_range("2025-01-01", periods=12, freq="MS")
    rows = [
        {"Area": a, "Date": d, "Electricity source": "Solar", "Generation (TWh)": v}
        for d in months
        for a, v in (("China", 4.0), ("World", 10.0))
    ]
    df = pd.DataFrame(rows)
    assert context.solar_share(df, "China", 2025) == pytest.approx(0.4)
    with pytest.raises(ValueError):
        context.solar_share(df.iloc[2:], "China", 2025)


def test_longitude_span_of_one_country():
    feats = [
        {
            "properties": {"adm0_a3": "CHN"},
            "geometry": {"type": "Polygon", "coordinates": [[[74, 30], [80, 31], [74, 30]]]},
        },
        {
            "properties": {"adm0_a3": "CHN"},
            "geometry": {"type": "MultiPolygon", "coordinates": [[[[120, 30], [134.5, 40], [120, 30]]]]},
        },
        {
            "properties": {"adm0_a3": "MNG"},
            "geometry": {"type": "Polygon", "coordinates": [[[140, 30], [141, 31], [140, 30]]]},
        },
    ]
    assert context.lon_span(feats, "CHN") == (74, 134.5)
