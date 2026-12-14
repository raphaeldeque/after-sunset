"""Known-answer tests for the California mapping from EIA-930 and the sign test."""

import numpy as np
import pandas as pd

from pipeline import harmonise as H


def eia_rows(with_split: bool) -> pd.DataFrame:
    """Two hours of EIA-930 CISO in our loader's column names.

    Hour 1: batteries charge 3,000 MW at midday. Hour 2: they discharge 5,000 MW at dusk.
    EIA's reported demand includes the charging; net generation counts it as negative output.
    """
    e = pd.DataFrame(
        {
            "ts_utc": pd.to_datetime(["2026-06-01 19:00", "2026-06-02 03:00"], utc=True),
            "solar": [15000.0, 0.0],
            "wind": [2000.0, 3000.0],
            "gas": [3000.0, 9000.0],
            "nuclear": [2200.0, 2200.0],
            "coal": [0.0, 0.0],
            "oil": [30.0, 30.0],
            "other": [-3000.0, 5000.0],  # batteries, in "Other Fuel Sources" for CISO
            "interchange": [-4000.0, -6000.0],  # EIA: + = net export
        }
    )
    if with_split:  # 2025+ files: hydro and pumped storage apart; geothermal reported
        e["hydro"] = [2500.0, 3500.0]
        e["pumped_storage"] = [np.nan, 100.0]
        e["geothermal"] = [700.0, 700.0]
    else:  # 2023 files: one hydro column, no geothermal
        e["hydro"] = [2500.0, 3600.0]
    fuels = [
        c
        for c in (
            "solar",
            "wind",
            "gas",
            "nuclear",
            "coal",
            "oil",
            "other",
            "hydro",
            "pumped_storage",
            "geothermal",
        )
        if c in e
    ]
    e["net_generation"] = e[fuels].sum(axis=1)
    e["demand"] = e["net_generation"] - e["interchange"] + (-e["other"]).clip(lower=0)  # incl. charging
    return e


def test_california_mapping_closes_and_excludes_charging():
    for split in (False, True):
        w, side = H.california_from_eia(eia_rows(split))
        supply = [c for c in H.C.CATEGORIES if c in w]
        residual = w["demand"] - w[supply].sum(axis=1)
        assert np.allclose(residual, 0.0), "balance must close by construction"
        assert list(w["battery"]) == [-3000.0, 5000.0]
        assert list(w["imports_net"]) == [4000.0, 6000.0]
        assert list(w["hydro"]) == [2500.0, 3600.0]  # pumped storage added when present
        # Reported demand keeps the charging; our demand does not.
        assert list(side["demand_reported"] - w["demand"]) == [3000.0, 0.0]
        assert list(side["charging"]) == [3000.0, 0.0]
        assert ("other" in w) == split  # geothermal only from 2025 files


def test_best_sign_picks_the_sign_that_closes_the_balance():
    w = pd.DataFrame({"demand": [100.0, 120.0], "hydro": [70.0, 80.0], "x": [-30.0, -40.0]})
    sign, ev = H.best_sign(w, "x", "test")  # raw column is + = export
    assert sign == -1
    assert ev["median_abs_residual_mw"]["-1"] == 0.0


def test_eia_loader_stops_on_empty_core_column():
    import pytest

    from pipeline.sources import eia930

    part = pd.DataFrame({c: ["1"] for c in eia930.CORE})
    eia930.check_core(part, "ok file")  # no error
    part["solar_a"] = None
    with pytest.raises(ValueError, match="solar_a"):
        eia930.check_core(part, "renamed-column file")


def test_drop_excluded_uses_each_grids_local_date(monkeypatch):
    """A range ending 15 Dec drops 23:00 on the 15th in California (07:00 UTC on the 16th),
    keeps midnight on the 16th, and leaves other grids alone."""
    from datetime import date

    monkeypatch.setattr(H.C, "EXCLUDED", {"CA": ((date(2025, 12, 1), date(2025, 12, 15), "test"),)})
    stamps = pd.to_datetime(["2025-11-30 07:00", "2025-12-16 07:00", "2025-12-16 08:00"], utc=True)
    long = pd.DataFrame(
        {
            "grid": ["CA"] * 3 + ["BR"] * 3,
            "ts_utc": list(stamps) * 2,
            "category": "solar",
            "mw": 1.0,
        }
    )
    kept, counts = H.drop_excluded(long)
    ca = kept[kept["grid"] == "CA"]["ts_utc"].dt.tz_convert("America/Los_Angeles")
    # 2025-11-30 07:00 UTC is 23:00 on 29 Nov in California: before the range, kept.
    assert [str(t) for t in ca] == ["2025-11-29 23:00:00-08:00", "2025-12-16 00:00:00-08:00"]
    assert (kept["grid"] == "BR").sum() == 3
    assert list(counts.values()) == [1]
