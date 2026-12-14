"""SMARD (Bundesnetzagentur) hourly data for Germany, used as an independent cross-check of
Energy-Charts (solar, load, pumped storage)."""

from __future__ import annotations

import json
import logging
from datetime import UTC, date, datetime

import pandas as pd

from .. import config as C
from ..manifest import get_json, save_json

log = logging.getLogger("after_sunset.smard")
DIR = C.RAW / "smard"
FILTERS = {
    4068: "solar",
    410: "demand",
    4070: "pumped_storage_gen",
    4067: "wind_onshore",
    1225: "wind_offshore",
}


def download(start: date, end: date, region: str = "DE", res: str = "hour") -> None:
    t0 = datetime(start.year, start.month, start.day, tzinfo=UTC).timestamp() * 1000
    t1 = datetime(end.year, end.month, end.day, tzinfo=UTC).timestamp() * 1000
    for fid in FILTERS:
        idx = get_json(C.SMARD_INDEX.format(fid=fid, region=region, res=res))["timestamps"]
        # each chunk file starts at a timestamp and covers one week
        wanted = [t for t in idx if t1 >= t >= t0 - 7 * 24 * 3600 * 1000]
        for ts in wanted:
            dest = DIR / f"{fid}" / f"{fid}_{region}_{res}_{ts}.json"
            if dest.exists():
                continue
            url = C.SMARD.format(fid=fid, region=region, res=res, ts=ts)
            save_json(url, None, get_json(url, polite_delay=1.0), dest)


def load() -> pd.DataFrame:
    frames = []
    for fid, name in FILTERS.items():
        for p in sorted((DIR / f"{fid}").glob("*.json")):
            series = json.loads(p.read_text()).get("series", [])
            df = pd.DataFrame(series, columns=["ms", "mw"]).dropna()
            df["ts_utc"] = pd.to_datetime(df["ms"], unit="ms", utc=True)
            df["series"] = name
            frames.append(df[["ts_utc", "series", "mw"]])
    if not frames:
        return pd.DataFrame(columns=["ts_utc", "series", "mw"])
    return pd.concat(frames).drop_duplicates(["ts_utc", "series"]).reset_index(drop=True)
