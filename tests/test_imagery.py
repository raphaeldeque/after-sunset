"""The satellite band: map markers, the case-day rule, and the cloud check in the frames."""

import pandas as pd

from pipeline.imagery import grid_cells


def test_grid_cells_sums_capacity_per_cell_and_drops_small_cells():
    p = pd.DataFrame(
        {
            "lat": [-22.9, -22.1, -22.5, -9.4, -30.0],
            "lon": [-43.2, -43.9, -43.5, -40.5, -51.2],
            "mw": [30.0, 15.0, 10.0, 80.0, 4.0],
        }
    )
    g = grid_cells(p, 1.0, 50).sort_values("mw").reset_index(drop=True)
    # Rio's three points share the cell centred on (-22.5, -43.5): 55 MW. Petrolina: 80 MW alone.
    # Porto Alegre's 4 MW cell is below the 50 MW floor.
    assert g[["clat", "clon", "mw"]].values.tolist() == [[-22.5, -43.5, 55.0], [-9.5, -40.5, 80.0]]


def test_holidays_include_carnival_and_the_fixed_dates():
    from datetime import date

    from pipeline.imagery import holidays_br

    h = holidays_br([2026])
    # Easter 2026 is 5 April: Carnival 16-17 Feb, Good Friday 3 Apr, Corpus Christi 4 Jun.
    for d in (date(2026, 2, 16), date(2026, 2, 17), date(2026, 4, 3), date(2026, 6, 4)):
        assert d in h
    assert {date(2026, 10, 12), date(2026, 11, 20), date(2026, 12, 25)} <= h
    assert date(2026, 10, 13) not in h


def test_choose_pair_needs_both_fleets_to_agree_and_skips_days_without_imagery():
    from datetime import date

    from pipeline.imagery import choose_pair

    d = [date(2026, 10, k) for k in (5, 6, 7, 8)] + [date(2026, 11, k) for k in (3, 4, 5)]
    cand = pd.DataFrame(
        {
            "date": d,
            "month": ["2026-10"] * 4 + ["2026-11"] * 3,
            # Oct 5 is cloudy for rooftops only (a split day), so it can never be the cloudy day.
            # Oct 7 is the clearest day on paper but has no imagery.
            "csi_utility": [0.95, 0.60, 1.00, 0.90, 0.95, 0.55, 0.80],
            "csi_rooftop": [0.40, 0.62, 0.98, 0.85, 0.90, 0.50, 0.80],
            "csi": [0.5] * 7,
        }
    )
    seen = []

    def complete(x):
        seen.append(x)
        return None if x == date(2026, 10, 7) else {"1900": "id"}

    best = choose_pair(cand, complete)
    # October is tried first (best case 0.98 - 0.62 = 0.36) but falls back to Oct 8: 0.85 - 0.62.
    # November then wins with 0.90 - 0.55 = 0.35.
    assert date(2026, 10, 7) in seen and date(2026, 10, 8) in seen
    assert best["month"] == "2026-11"
    assert best["clear"][0]["date"] == date(2026, 11, 3)
    assert best["cloudy"][0]["date"] == date(2026, 11, 4)
    assert abs(best["gap"] - 0.35) < 1e-9


def test_cos_zenith_matches_pvlib():
    import numpy as np
    import pvlib

    from pipeline.imagery import cos_zenith

    for when, lat, lon in (
        ("2026-11-03 19:00", -23.0, -46.0),
        ("2026-11-16 20:30", -9.4, -40.5),
        ("2026-06-21 15:00", -30.0, -51.2),
    ):
        ts = pd.Timestamp(when, tz="UTC")
        ref = pvlib.solarposition.get_solarposition(pd.DatetimeIndex([ts]), lat, lon)["zenith"].iloc[0]
        mine = np.degrees(np.arccos(cos_zenith(np.array(lat), np.array(lon), ts)))
        assert abs(mine - ref) < 0.3


def test_capacity_grid_matches_the_image_grid_and_drops_points_outside():
    import numpy as np

    from pipeline.imagery import capacity_grid, target_grid

    lat, lon = target_grid()
    p = pd.DataFrame(
        {
            "lat": [-22.91, -22.93, -9.41, 5.0],
            "lon": [-43.22, -43.24, -40.52, -60.0],
            "mw": [3.0, 2.0, 7.0, 9.0],
        }
    )
    g = capacity_grid(p, lat, lon)
    assert g.sum() == 12.0  # the point at 5N lies outside the crop
    # The two Rio points share one 0.05 degree cell; each lands in the cell whose centre is nearest.
    for la, lo, mw in ((-22.92, -43.23, 5.0), (-9.41, -40.52, 7.0)):
        r, c = np.unravel_index(np.argmin((lat - la) ** 2 + (lon - lo) ** 2), lat.shape)
        assert g[r, c] == mw


def test_fleet_cloud_reads_albedo_and_skips_low_sun():
    import numpy as np

    from pipeline.imagery import fleet_cloud

    # Four cells of 10 MW. Reflectance factor = albedo x cos(zenith); the last cell has the sun
    # at 84 degrees, too low to judge.
    mu = np.array([[0.5, 0.5], [0.5, 0.1]])
    refl = np.array([[0.05, 0.225], [0.30, 0.09]])  # albedo 0.10, 0.45, 0.60 (and 0.9, not judged)
    cap = np.full((2, 2), 10.0)
    out = fleet_cloud(refl, mu, cap)
    assert out["sunlit"] == 0.75
    assert out["cloud_0.3"] == out["cloud_0.4"] == round(2 / 3, 3)
    assert out["cloud_0.5"] == round(1 / 3, 3)
    # Under half the fleet sunlit: no verdict.
    low = fleet_cloud(refl, np.full((2, 2), 0.1), cap)
    assert low["sunlit"] == 0.0 and low["cloud_0.4"] is None
