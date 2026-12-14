"""CAISO "Today's Outlook" history: 5-minute fuel mix (incl. Batteries) and demand.

Official CAISO files, one CSV per day, times in Pacific local time (DST-aware). These are
the same numbers CAISO shows on its public dashboard. We use them for California because
EIA-930 only split out battery storage from 2025, and Ember's comparison starts in 2023.
"""

from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

import pandas as pd

from .. import config as C
from ..manifest import fetch
from ..util import pmap

log = logging.getLogger("after_sunset.caiso")
DIR = C.RAW / "caiso"
TZ = "America/Los_Angeles"

FUEL_MAP = {
    "Solar": "solar",
    "Wind": "wind",
    "Geothermal": "other",
    "Biomass": "bio_other",
    "Biogas": "bio_other",
    "Small hydro": "hydro",
    "Large Hydro": "hydro",
    "Coal": "coal",
    "Nuclear": "nuclear",
    "Natural Gas": "gas",
    "Batteries": "battery",
    "Imports": "imports_net",
    "Other": "other",
}


def download(days: list[date]) -> list[Path]:
    jobs = [(d, k) for d in days for k in ("fuelsource", "demand")]

    def one(job):
        d, kind = job
        url = C.CAISO_HISTORY.format(ymd=f"{d:%Y%m%d}", kind=kind)
        return fetch(url, DIR / kind / f"{d:%Y}" / f"{kind}_{d:%Y%m%d}.csv", min_bytes=200)

    paths, failed = pmap(one, jobs, "caiso_download", max_workers=6)
    if failed:
        log.warning("CAISO: %d files failed, e.g. %s", len(failed), failed[:2])
    return paths


def _localize(day: date, times: pd.Series) -> pd.DatetimeIndex:
    """Turn 'HH:MM' strings for one local day into UTC timestamps, handling DST days."""
    local = pd.to_datetime(f"{day:%Y-%m-%d} " + times.astype(str), format="%Y-%m-%d %H:%M")
    idx = pd.DatetimeIndex(local)
    # CAISO files always hold 288 rows, so DST days do not add up. Verified 10 Dec 2026:
    # spring-forward files list 02:00-02:55, a time that did not exist; fall-back files list
    # 01:00-01:55 once, though that hour happened twice. Both become NaT and are dropped,
    # leaving 23 clean hours. (Times are local clock time with DST: CAISO solar vs EIA-930
    # solar correlates best at lag 0 in winter (0.998) and in summer (0.9997).)
    aware = idx.tz_localize(TZ, ambiguous="NaT", nonexistent="NaT")
    return aware.tz_convert("UTC")


def load_day(day: date) -> pd.DataFrame | None:
    """One day as 5-minute rows: ts_utc plus MW by our categories and demand."""
    fpath = DIR / "fuelsource" / f"{day:%Y}" / f"fuelsource_{day:%Y%m%d}.csv"
    dpath = DIR / "demand" / f"{day:%Y}" / f"demand_{day:%Y%m%d}.csv"
    if not (fpath.exists() and dpath.exists()):
        return None
    f = pd.read_csv(fpath)
    dmd = pd.read_csv(dpath)
    f = f.dropna(subset=["Time"])
    dmd = dmd.dropna(subset=["Time"])
    if f.empty or dmd.empty:
        return None
    try:
        f["ts_utc"] = _localize(day, f["Time"])
        dmd["ts_utc"] = _localize(day, dmd["Time"])
    except (ValueError, TypeError) as e:  # malformed day; the hour gap shows in completeness
        log.warning("CAISO %s: cannot localise times (%s)", day, e)
        return None
    n_bad = int(f["ts_utc"].isna().sum())
    if n_bad:
        log.info("CAISO %s: dropped %d five-minute rows with no valid local time (DST)", day, n_bad)
    f, dmd = f.dropna(subset=["ts_utc"]), dmd.dropna(subset=["ts_utc"])
    out = pd.DataFrame({"ts_utc": f["ts_utc"]})
    for col, cat in FUEL_MAP.items():
        if col in f:
            out[cat] = out.get(cat, 0) + pd.to_numeric(f[col], errors="coerce")
    d = dmd[["ts_utc", "Current demand"]].rename(columns={"Current demand": "demand"})
    out = out.merge(d, on="ts_utc", how="left")
    out["day"] = pd.Timestamp(day)
    return out


def hourly(days: list[date]) -> pd.DataFrame:
    """Hourly means (MW) by UTC hour start, from the 5-minute files."""
    frames = [x for x in (load_day(d) for d in days) if x is not None]
    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames, ignore_index=True)
    df["ts_utc"] = df["ts_utc"].dt.floor("h")
    num = [c for c in df.columns if c not in ("ts_utc", "day")]
    g = df.groupby("ts_utc")[num]
    h = g.mean()
    h["n_5min"] = g.size()
    return h.reset_index()
