"""Why China is not a chapter: the numbers the site's paragraph quotes.

* China's share of the world's solar generation in 2025, from Ember's monthly data.
* China's span of longitude, from Natural Earth's 1:50m provinces (the outlines the region
  map already uses).
* When the sun is highest, on average over 2025, in Shanghai and Ürümqi on Beijing time
  (pvlib's SPA transit times; city positions from Natural Earth). China keeps one official
  time, so a national average day blends evenings that start hours apart.

Output: data/processed/context.json
"""

from __future__ import annotations

import json
import logging

import pandas as pd
import pvlib

from . import config as C
from .sources import ember

log = logging.getLogger("after_sunset.context")
NE_STATES = C.RAW / "naturalearth" / "ne_50m_admin_1_states_provinces.geojson"
NE_PLACES = C.RAW / "naturalearth" / "ne_50m_populated_places_simple.geojson"
CITIES = ("Shanghai", "Ürümqi")
YEAR = 2025


def solar_share(df: pd.DataFrame, area: str, year: int) -> float:
    """Area's solar generation over the world's, summed over the year's months."""
    s = df[(df["Electricity source"] == "Solar") & (df["Date"].dt.year == year)]
    n = s.groupby("Area")["Date"].nunique()
    if n.get(area) != 12 or n.get("World") != 12:
        raise ValueError(f"Ember solar {year}: months {area} {n.get(area)}, World {n.get('World')}")
    g = s.groupby("Area")["Generation (TWh)"].sum()
    return float(g[area] / g["World"])


def lon_span(features: list[dict], adm0: str) -> tuple[float, float]:
    lons = []
    for f in features:
        if f["properties"].get("adm0_a3") != adm0:
            continue
        g = f["geometry"]
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        lons += [pt[0] for poly in polys for ring in poly for pt in ring]
    return min(lons), max(lons)


def mean_solar_noon(lat: float, lon: float, tz: str, year: int) -> float:
    """Mean local clock time of solar transit over a year, in hours."""
    days = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D", tz=tz)
    t = pvlib.solarposition.sun_rise_set_transit_spa(days, lat, lon)["transit"]
    return float((t.dt.hour + t.dt.minute / 60 + t.dt.second / 3600).mean())


def hhmm(hours: float) -> str:
    m = round(hours * 60)
    return f"{m // 60:02d}:{m % 60:02d}"


def build() -> dict:
    df = ember.load(["China", "World"])
    feats = json.loads(NE_STATES.read_text())["features"]
    lo, hi = lon_span(feats, "CHN")
    places = {
        f["properties"]["name"]: f["properties"]
        for f in json.loads(NE_PLACES.read_text())["features"]
        if f["properties"].get("adm0_a3") == "CHN"
    }
    noon = {}
    for c in CITIES:
        p = places[c]
        h = mean_solar_noon(p["latitude"], p["longitude"], "Asia/Shanghai", YEAR)
        noon[c] = {"lat": round(p["latitude"], 3), "lon": round(p["longitude"], 3), "solar_noon": hhmm(h)}
    out = {
        "china": {
            "solar_share_world": round(solar_share(df, "China", YEAR), 4),
            "solar_year": YEAR,
            "lon_min": round(lo, 2),
            "lon_max": round(hi, 2),
            "lon_span_deg": round(hi - lo, 1),
            "solar_noon_beijing_time": noon,
        },
        "sources": {
            "solar": "Ember monthly electricity data (CC BY 4.0)",
            "outlines_and_cities": "Natural Earth 1:50m (public domain)",
            "sun": "pvlib, SPA transit times",
        },
    }
    (C.PROCESSED / "context.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    log.info("context: %s", out["china"])
    return out


if __name__ == "__main__":  # pragma: no cover
    print(json.dumps(build(), indent=1, ensure_ascii=False))
