"""Ember monthly electricity data (global release), used for reconciliation and for the
lifecycle emissions intensity Ember assigns to each source."""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

from .. import config as C
from ..manifest import fetch

log = logging.getLogger("after_sunset.ember")
DEST = C.RAW / "ember" / "release_generation_monthly_global.csv"


def download() -> Path:
    return fetch(C.EMBER_MONTHLY, DEST, min_bytes=1_000_000, refresh=False)


def load(areas: list[str] | None = None) -> pd.DataFrame:
    df = pd.read_csv(DEST)
    if areas:
        df = df[df["Area"].isin(areas)]
    df["Date"] = pd.to_datetime(df["Date"])
    return df


def emission_factors(df: pd.DataFrame) -> pd.DataFrame:
    """gCO2e/kWh per source implied by Ember's own monthly data (emissions / generation).

    Ember applies lifecycle factors by source; we recover them instead of retyping them,
    and check they are constant across countries and months.
    """
    agg = df["Is aggregated source"].astype(str).str.strip().str.lower() == "true"
    x = df[(df["Area type"] == "Country or economy") & (~agg)].copy()
    x = x[(x["Generation (TWh)"] > 0.01) & x["Emissions (MtCO2e)"].notna()]
    x["ef"] = x["Emissions (MtCO2e)"] * 1e3 / x["Generation (TWh)"]  # Mt/TWh = kg/kWh
    g = x.groupby("Electricity source")["ef"].describe(percentiles=[0.05, 0.5, 0.95])
    return g.reset_index()
