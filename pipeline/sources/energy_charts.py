"""Germany: Energy-Charts (Fraunhofer ISE) public and total power, 15-minute resolution.

Attribution required: "Energy-Charts / Fraunhofer ISE". Dates in the API are Berlin-local and
the end day is inclusive. Pumped-storage consumption is reported as a negative number. The
sign of cross-border trading is determined from the energy balance (see harmonise.py).
"""

from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path

import pandas as pd

from .. import config as C
from ..manifest import get_json, save_json
from ..util import months, pmap, settled

log = logging.getLogger("after_sunset.energy_charts")
DIR = C.RAW / "energy_charts"

PROD_MAP = {
    "Nuclear": "nuclear",
    "Fossil brown coal / lignite": "coal",
    "Fossil hard coal": "coal",
    "Fossil coal-derived gas": "coal",
    "Fossil gas": "gas",
    "Fossil oil": "oil",
    "Biomass": "bio_other",
    "Waste": "bio_other",
    "Geothermal": "bio_other",
    "Others": "other",
    "Hydro Run-of-River": "hydro",
    "Hydro water reservoir": "hydro",
    "Hydro pumped storage": "pumped_storage",
    "Hydro pumped storage consumption": "pumped_storage",
    "Wind offshore": "wind",
    "Wind onshore": "wind",
    "Solar": "solar",
    "Cross border electricity trading": "trade_raw",
    "Load": "demand",
    "Load (incl. self-consumption)": "demand_incl_self",
}


def download(start: date, end: date, endpoint: str, country: str = "de") -> list[Path]:
    jobs = months(start, end)

    def one(m):
        m0, m1 = m
        dest = DIR / endpoint / f"{endpoint}_{country}_{m0:%Y%m}.json"
        if dest.exists() and settled(m1):
            return dest
        url = C.ENERGY_CHARTS.format(endpoint=endpoint)
        params = {"country": country, "start": f"{m0}", "end": f"{m1}"}
        # The API documents 2 requests per minute per endpoint (api.energy-charts.info/llms.txt).
        data = get_json(url, params=params, timeout=180, polite_delay=31.0)
        return save_json(url, params, data, dest)

    paths, failed = pmap(one, jobs, f"energy_charts_{endpoint}", max_workers=1)
    if failed:
        log.warning("Energy-Charts %s: %d months failed: %s", endpoint, len(failed), failed[:3])
    return paths


def load(endpoint: str, country: str = "de") -> pd.DataFrame:
    """Long table: ts_utc (interval start), name, category, mw (15-minute values)."""
    frames = []
    for p in sorted((DIR / endpoint).glob(f"{endpoint}_{country}_*.json")):
        d = json.loads(p.read_text())
        ts = pd.to_datetime(d["unix_seconds"], unit="s", utc=True)
        for pt in d["production_types"]:
            cat = PROD_MAP.get(pt["name"])
            if cat is None:
                continue
            frames.append(
                pd.DataFrame(
                    {
                        "ts_utc": ts,
                        "name": pt["name"],
                        "category": cat,
                        "mw": pd.to_numeric(pd.Series(pt["data"]), errors="coerce"),
                    }
                )
            )
    if not frames:
        return pd.DataFrame(columns=["ts_utc", "name", "category", "mw"])
    df = pd.concat(frames, ignore_index=True)
    return df.drop_duplicates(["ts_utc", "name"]).reset_index(drop=True)
