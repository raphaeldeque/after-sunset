"""IBGE municipal boundaries (official, open data): one centroid per municipality.

Used to place rooftop solar, which ANEEL registers by municipality (IBGE code) and not by
coordinates. Source: IBGE malhas API v3, Brazil by municipality, minimum quality GeoJSON.
"""

from __future__ import annotations

import json
import logging

import numpy as np
import pandas as pd

from .. import config as C
from ..manifest import fetch

log = logging.getLogger("after_sunset.ibge")
URL = (
    "https://servicodados.ibge.gov.br/api/v3/malhas/paises/BR"
    "?formato=application/vnd.geo%2Bjson&qualidade=minima&intrarregiao=municipio"
)
DEST = C.RAW / "ibge" / "municipios_malha_minima.geojson"
OUT = C.PROCESSED / "ibge_municipality_centroids.csv"


def ring_centroid(ring: list) -> tuple[float, float, float]:
    """|area| and centroid (x, y) of one closed ring, by the shoelace formula (degrees)."""
    xy = np.asarray(ring, dtype="float64")
    x, y = xy[:, 0], xy[:, 1]
    x1, y1 = np.roll(x, -1), np.roll(y, -1)
    cross = x * y1 - x1 * y
    a = cross.sum() / 2
    if a == 0:
        return 0.0, float(x.mean()), float(y.mean())
    return abs(a), float(((x + x1) * cross).sum() / (6 * a)), float(((y + y1) * cross).sum() / (6 * a))


def feature_centroid(geom: dict) -> tuple[float, float]:
    """Area-weighted centroid of a Polygon or MultiPolygon; holes subtract."""
    polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
    tot = sx = sy = 0.0
    for poly in polys:
        for k, ring in enumerate(poly):
            a, cx, cy = ring_centroid(ring)
            w = a if k == 0 else -a
            tot, sx, sy = tot + w, sx + w * cx, sy + w * cy
    return sx / tot, sy / tot


def centroids() -> pd.DataFrame:
    """code (7-digit IBGE int), lat, lon for every municipality."""
    if OUT.exists():
        return pd.read_csv(OUT)
    fetch(URL, DEST, min_bytes=1_000_000, timeout=180)
    d = json.loads(DEST.read_text())
    rows = []
    for f in d["features"]:
        lon, lat = feature_centroid(f["geometry"])
        rows.append({"code": int(f["properties"]["codarea"]), "lat": lat, "lon": lon})
    df = pd.DataFrame(rows)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT, index=False)
    log.info("IBGE: %d municipality centroids", len(df))
    return df
