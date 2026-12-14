"""Emission factors (gCO2e/kWh) per grid and category, taken from Ember's own monthly data.

Ember publishes an emissions intensity for every country, source and month. We use the
generation-weighted mean over the last 12 months, so our hourly intensities are on the same
basis as Ember's. Where a category has no Ember twin we say so:

* California has no Ember series of its own; we use the United States factors.
* Brazil's ONS "thermal" is one total. We weight Ember's Brazil coal, gas, other fossil and
  nuclear by their generation. Bioenergy is left out because ONS mostly does not dispatch it
  (Ember methodology); this is a medium-confidence approximation.
"""

from __future__ import annotations

import json
import logging

import pandas as pd

from . import config as C
from .sources import ember

log = logging.getLogger("after_sunset.emissions")

EMBER_AREA = {"BR": "Brazil", "CA": "United States", "DE": "Germany", "IN": "India"}
SIMPLE = {
    "solar": "Solar",
    "wind": "Wind",
    "hydro": "Hydro",
    "nuclear": "Nuclear",
    "coal": "Coal",
    "gas": "Gas",
    "oil": "Other fossil",
    "bio_other": "Bioenergy",
}
OTHER = {"BR": "Other fossil", "CA": "Other renewables", "DE": "Other fossil", "IN": "Other fossil"}


def _weighted(df: pd.DataFrame, sources: list[str]) -> float:
    x = df[df["Electricity source"].isin(sources)]
    g = x["Generation (TWh)"].sum()
    return float(x["Emissions (MtCO2e)"].sum() * 1e3 / g) if g > 0 else float("nan")


def _factor(area_df: pd.DataFrame, sources: list[str], last12: list) -> tuple[float, str | None]:
    """Factor over the last 12 months. If the source did not run then (Germany's nuclear
    after April 2023), use the latest 12 months in which it did, and say which months."""
    v = _weighted(area_df[area_df["Date"].isin(last12)], sources)
    if pd.notna(v):
        return v, None
    ran = area_df[area_df["Electricity source"].isin(sources) & (area_df["Generation (TWh)"] > 0)]
    months = sorted(ran["Date"].unique())[-12:]
    if not months:
        return float("nan"), None
    v = _weighted(area_df[area_df["Date"].isin(months)], sources)
    return v, f"{pd.Timestamp(months[0]):%Y-%m}..{pd.Timestamp(months[-1]):%Y-%m}"


def build(window: C.Window = C.LAST12) -> dict:
    df = ember.load()
    areas = set(EMBER_AREA.values())
    df = df[df["Area"].isin(areas)]
    # Ember's monthly data lag by ~2 months; use the 12 latest months available per area.
    out, prov = {}, {}
    for g, area in EMBER_AREA.items():
        a = df[(df["Area"] == area) & (df["Date"] <= pd.Timestamp(window.end))]
        last = sorted(a["Date"].unique())[-12:]
        wanted = {cat: [src] for cat, src in SIMPLE.items()} | {"other": [OTHER[g]]}
        if g == "BR":
            wanted["thermal_mixed"] = ["Coal", "Gas", "Other fossil", "Nuclear"]
        ef, fallback = {}, {}
        for cat, sources in wanted.items():
            v, used = _factor(a, sources, last)
            if pd.notna(v):
                ef[cat] = round(v, 1)
            if used:
                fallback[cat] = used
        out[g] = ef
        prov[g] = {
            "ember_area": area,
            "months": [str(pd.Timestamp(m).date()) for m in (last[0], last[-1])],
            "fallback_months": fallback,
        }
    (C.PROCESSED / "emission_factors.json").write_text(json.dumps(out, indent=2))
    (C.PROCESSED / "emission_factors_provenance.json").write_text(json.dumps(prov, indent=2))
    log.info("emission factors: %s", out)
    return out
