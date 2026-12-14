"""Brazil's region map: the area test, population check, outlines and plant cells."""

import numpy as np
import pandas as pd
import pytest

from pipeline import geo


def _month(extra_in_n: float = 0.0) -> pd.DataFrame:
    """Synthetic half-hours where every region equals its areas plus losses."""
    rng = np.random.default_rng(1)
    idx = pd.date_range("2026-05-01", periods=48, freq="30min", tz="UTC")
    w = pd.DataFrame(index=idx)
    for reg, areas in geo.REGION_AREAS.items():
        total = 0
        for a in [*areas, geo.LOSSES[reg]]:
            w[a] = rng.uniform(100, 1000, len(idx))
            total = total + w[a]
        w[geo.REGION_CODE[reg]] = total
    w["TOCO"] = 0.0
    w["N"] = w["N"] - extra_in_n * w["RR"]  # extra_in_n=1: the region's load leaves Roraima out
    return w


def test_areas_that_add_up_pass():
    c = geo.check_month(_month())
    assert all(r["ok"] for r in c["regions"].values())
    assert c["zero_load_areas"] == ["TOCO"]


def test_an_area_outside_its_region_is_named():
    c = geo.check_month(_month(extra_in_n=1.0))
    assert not c["regions"]["N"]["ok"]
    assert c["regions"]["N"]["outside"] == ["RR"]
    assert c["regions"]["S"]["ok"]


def test_a_missing_area_fails_the_check():
    c = geo.check_month(_month().drop(columns=["SC"]))
    assert not c["regions"]["S"]["ok"]
    assert c["regions"]["S"]["missing_areas"] == ["SC"]


def test_join_time_finds_the_half_hour_an_area_starts_counting():
    w = _month(extra_in_n=1.0)  # Roraima outside the North...
    switch = w.index[30]
    w.loc[w.index >= switch, "N"] += w.loc[w.index >= switch, "RR"]  # ...then inside from here on
    assert geo.join_time(w, "N", "RR") == switch


def test_join_time_is_none_without_a_switch():
    assert geo.join_time(_month(), "N", "RR") is None  # counted throughout
    assert geo.join_time(_month(extra_in_n=1.0), "N", "RR") is None  # never counted


def test_official_pairing_one_region_per_state():
    d = pd.DataFrame(
        {
            "din_interrupcaocarga": pd.to_datetime(["2007-01-02", "2015-06-01", "2026-12-11"]),
            "id_estado": ["PA", "AP", "PA"],
            "id_subsistema": ["N", "N", "N"],
        }
    )
    o = geo.official_state_regions(d)
    assert o["state_region"] == {"AP": "N", "PA": "N"}
    assert (o["records"], o["first"], o["last"]) == (3, "2007-01-02", "2026-12-11")
    d.loc[2, "id_subsistema"] = "SE"
    with pytest.raises(ValueError, match="PA"):
        geo.official_state_regions(d)


def test_every_state_gets_one_region():
    m = geo.state_regions()
    assert len(m) == 27
    assert m["TO"] == "N" and m["BA"] == "NE" and m["SE"] == "NE" and m["AC"] == "SE"


def test_population_must_add_up_to_brazil():
    ufs = [{"id": i, "sigla": s} for i, s in enumerate(sorted(geo.state_regions()), start=11)]
    series = [{"localidade": {"id": "1", "nivel": {"id": "N1"}}, "serie": {"2022": "2700"}}]
    series += [
        {"localidade": {"id": str(u["id"]), "nivel": {"id": "N3"}}, "serie": {"2022": "100"}} for u in ufs
    ]
    pop = [{"resultados": [{"series": series}]}]
    assert geo.parse_population(pop, ufs)["brazil"] == 2700
    series[0]["serie"]["2022"] = "2701"
    with pytest.raises(ValueError):
        geo.parse_population(pop, ufs)


def test_outline_drops_the_shared_border():
    left = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]}
    right = {"type": "Polygon", "coordinates": [[[1, 0], [2, 0], [2, 1], [1, 1], [1, 0]]]}
    seg = geo.outline_segments([left, right])
    assert len(seg) == 6
    assert ((1.0, 0.0), (1.0, 1.0)) not in seg
    assert geo.centroid([left, right]) == pytest.approx((1.0, 0.5))


def test_plants_are_summed_by_cell_at_their_weighted_centre():
    p = pd.DataFrame(
        {
            "kind": ["wind", "wind", "wind", "hydro"],
            "name": ["A", "B", "C", "D"],
            "mw": [30.0, 10.0, 50.0, 100.0],
            "lat": [-5.1, -5.3, -9.9, -5.2],
            "lon": [-36.1, -36.3, -40.1, -36.2],
        }
    )
    c = geo.bin_plants(p)
    w = c[(c["kind"] == "wind") & (c["n"] == 2)].iloc[0]
    assert w["mw"] == 40.0 and w["top"] == "A"
    assert w["lat"] == pytest.approx((-5.1 * 30 - 5.3 * 10) / 40)
    assert len(c) == 3  # two wind cells and one hydro cell


def test_coastal_points_count_as_inside():
    sq = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]}
    lon, lat = np.array([0.5, 1.1, 3.0]), np.array([0.5, 0.5, 0.5])
    assert list(geo.inside_brazil(lon, lat, [sq])) == [True, True, False]


def test_area_of_a_one_degree_square_at_the_equator():
    sq = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]}
    assert geo.area_km2([sq]) == pytest.approx(111.195**2, rel=0.001)


def test_small_squares_are_left_out_and_counted():
    # Solar: one 40 MW plant, one square of two 1 kW systems, one square with a 3 MW plant.
    p = pd.DataFrame(
        {
            "kind": ["solar", "solar", "solar", "solar", "hydro"],
            "lat": [-10.2, -2.1, -2.2, -20.3, -20.3],
            "lon": [-40.2, -50.1, -50.2, -45.3, -45.3],
            "mw": [40.0, 0.001, 0.001, 3.0, 12.0],
            "name": ["UFV Big", "Person A", "Person B", "UFV Small", "PCH"],
        }
    )
    drawn, stats = geo.drawn_squares(geo.bin_plants(p), min_mw=5.0)
    assert sorted(drawn["top"]) == ["PCH", "UFV Big"]  # no owner's name survives
    s = stats["solar"]
    assert (s["squares"], s["small_squares"], s["small_only_under_10kw"]) == (3, 2, 1)
    assert s["small_mw"] == pytest.approx(3.0, abs=0.05)
    assert s["small_share"] == pytest.approx(3.002 / 43.002, abs=1e-4)
    assert stats["hydro"]["small_squares"] == 0
