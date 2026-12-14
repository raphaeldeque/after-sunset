"""India: the national load despatch centre's SCADA readings, as deposited on Mendeley Data.

Grid-India's own endpoints did not answer from here (grid_india.py). This deposit holds
readings from the National Load Despatch Centre's SCADA system, "provided by North-Eastern
Regional Load Despatch Centre, Grid-India" (dataset page), under CC BY 4.0:

    Mukherjee, D., Kalita, K. and Kumar, S. (2025). Electricity Demand, Solar and Wind
    Generation Data (September 2021- June 2025) of India at 1-hour interval. Mendeley Data,
    V2. doi:10.17632/y58jknpgs8.2

What the files hold (checked file by file, DATA_ISSUES.md issue 20):
* Oct 2022 to Dec 2023: one workbook per month, one reading every 10 seconds, generation by
  source. Row 0 holds SCADA tag ids, row 1 tag names. "Total" is the sum of the six sources.
* Jan 2024 to 24 Jun 2025: one workbook, hourly demand, wind, solar and total generation.
* Sep 2021 to Sep 2022 (5-minute readings) is not used.

We use Jan-Jun 2023 (by source) and Jan-Jun 2024 and 2025 (net load only). Every file is
checked against the SHA-256 that Mendeley publishes for it.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from .. import config as C
from ..manifest import fetch

log = logging.getLogger("after_sunset.mendeley_india")
DIR = C.RAW / "mendeley_india"
LISTING = "https://data.mendeley.com/public-api/datasets/y58jknpgs8/files?folder_id=root&version=2"
DOI = "10.17632/y58jknpgs8.2"
TZ = "Asia/Kolkata"  # IST, no daylight saving; checked against the sun in validate.py
MONTHS_2023 = ["January", "February", "March", "April", "May", "June"]
HOURLY_FILE = "January 2024- June 2025.xlsx"  # sic: the publisher's file name
WANTED = [f"{m} 2023.xlsx" for m in MONTHS_2023] + [HOURLY_FILE]

# SCADA tag name (row 1 of Sheet1) -> our category. NLDC's "thermal only" excludes gas: in
# Grid-India's reports thermal means coal and lignite, so it maps to "coal" (METHODS.md).
TAGS = {
    "TOTAL_THM_ONLY|P": "coal",
    "TOTAL_NLDC_GAS|P": "gas",
    "TOTAL_NLDC_HYD|P": "hydro",
    "TOTAL_NLDC_NPC|P": "nuclear",
    "ALL_INDIA_WIND|P": "wind",
    "ALL_IND_SOLAR|P": "solar",
    "NLDC_DEMAND|P": "demand",
}
SUPPLY = ["coal", "gas", "hydro", "nuclear", "wind", "solar"]
SAMPLES_PER_HOUR = 360  # one reading every 10 seconds
MIN_COVERAGE = 0.9  # an hour needs 90% of its readings
STUCK_SAMPLES = 180  # identical readings for 30 minutes or more count as stuck
HOURLY_COLUMNS = {
    "Timestamp": "ts_local",
    "Demand (MW)": "demand",
    "Wind (MW)": "wind",
    "Solar (MW)": "solar",
    "Total Generation (MW)": "total",
}


def _safe(name: str) -> str:
    return name.replace(" ", "_")


def listing() -> list[dict]:
    """Mendeley's file list for version 2: names, download links and SHA-256 per file."""
    dest = fetch(LISTING, DIR / "files_v2.json", min_bytes=1_000, refresh=False)
    return json.loads(dest.read_text())


def download() -> list[Path]:
    files = {f["filename"]: f for f in listing()}
    missing = [n for n in WANTED if n not in files]
    if missing:
        raise RuntimeError(f"Mendeley listing lacks {missing}")
    out = []
    for name in WANTED:
        cd = files[name]["content_details"]
        out.append(
            fetch(
                cd["download_url"],
                DIR / _safe(name),
                min_bytes=int(cd["size"]),
                expect_sha256=cd["sha256_hash"],
                timeout=600,
            )
        )
    return out


# ------------------------------------------------------------------ parsing
def scada_to_hourly(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """One month of 10-second SCADA readings (Sheet1, read with header=None) -> hourly values.

    Columns are found by tag name, not position, so a reordered sheet fails loudly instead of
    mislabelling a source. Two faults occur in these files (DATA_ISSUES.md issue 20):
    * the whole feed drops to 0 for a minute or two, a few times a month. One such dropout
      moves an hourly mean by up to 14 GW, so each hour takes the median of its readings;
    * a tag sticks at one value (hydro read exactly 0 from 28 Jan 2023 05:30 to 29 Jan 05:30).
      Runs of 30 minutes or more of identical readings are removed.
    A value needs 90% of its hour's readings. Returns the hourly frame (index: hour start,
    local time as published) and quality counts.
    """
    names = raw.iloc[1].astype(str).str.strip()
    cols = {}
    for tag, cat in TAGS.items():
        hit = names[names == tag].index
        if len(hit) != 1:
            raise ValueError(f"SCADA sheet: expected one column tagged {tag}, found {len(hit)}")
        cols[hit[0]] = cat
    t = pd.to_datetime(raw.iloc[2:, 0], errors="coerce")
    df = raw.iloc[2:][list(cols)].rename(columns=cols).apply(pd.to_numeric, errors="coerce")
    df.index = t
    df = df[df.index.notna()].sort_index()
    q: dict = {
        "readings": len(df),
        "duplicate_stamps": int(df.index.duplicated().sum()),
        "missing_share_max": round(float(df.isna().mean().max()), 6),
    }
    df = df[~df.index.duplicated(keep="first")].copy()
    stuck = {}
    for c in df:
        run = (df[c].diff() != 0).cumsum()
        hit = df.groupby(run)[c].transform("size") >= STUCK_SAMPLES
        stuck[c] = int(hit.sum())
        df.loc[hit, c] = np.nan
    q["stuck_readings_removed"] = stuck
    n = df.resample("1h").count()
    median = df.resample("1h").median().where(n >= MIN_COVERAGE * SAMPLES_PER_HOUR)
    mean = df.resample("1h").mean().where(n >= MIN_COVERAGE * SAMPLES_PER_HOUR)
    q["hours_with_mean_median_gap_over_1gw"] = {
        c: int(((mean[c] - median[c]).abs() > 1000).sum()) for c in df
    }
    q["max_abs_mean_minus_median_mw"] = {c: round(float((mean[c] - median[c]).abs().max()), 1) for c in df}
    median = median.dropna(subset=["demand"])
    q["hours_kept"] = len(median)
    q["values_missing"] = {c: int(median[c].isna().sum()) for c in df}
    median.index.name = "ts_local"
    return median, q


def hourly_report(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """The Jan 2024 - Jun 2025 workbook (sheet "Report", read with its header row)."""
    if list(raw.columns) != list(HOURLY_COLUMNS):
        raise ValueError(f"hourly sheet: unexpected columns {list(raw.columns)}")
    df = raw.rename(columns=HOURLY_COLUMNS)
    df["ts_local"] = pd.to_datetime(df["ts_local"], format="%d-%m-%Y %H:%M:%S", errors="coerce")
    df = df.dropna(subset=["ts_local"]).set_index("ts_local").sort_index()
    df = df.apply(pd.to_numeric, errors="coerce")
    full = pd.date_range(df.index.min(), df.index.max(), freq="1h")
    q = {
        "rows": len(df),
        "first": str(df.index.min()),
        "last": str(df.index.max()),
        "duplicate_stamps": int(df.index.duplicated().sum()),
        "missing_hours": len(full.difference(df.index)),
        "missing_values": {c: int(df[c].isna().sum()) for c in df},
    }
    return df[~df.index.duplicated(keep="first")], q


def build_hourly() -> pd.DataFrame:
    """Parse the downloaded files into one hourly frame (local IST) and a quality record.

    Writes data/processed/in_hourly.parquet and in_quality.json. Jan-Jun 2023 carries all
    sources; 2024 and 2025 carry demand, wind and solar only.
    """
    frames, quality = [], {"doi": DOI}
    for m in MONTHS_2023:
        f = DIR / _safe(f"{m} 2023.xlsx")
        raw = pd.read_excel(f, sheet_name="Sheet1", header=None, engine="calamine")
        h, q = scada_to_hourly(raw)
        frames.append(h)
        quality[f"{m} 2023"] = q
        log.info("India %s 2023: %s", m, q)
    raw = pd.read_excel(DIR / _safe(HOURLY_FILE), sheet_name="Report", engine="calamine")
    h, q = hourly_report(raw)
    quality["Jan 2024 - Jun 2025"] = q
    frames.append(h[["demand", "wind", "solar"]])
    out = pd.concat(frames).sort_index()
    out = out[~out.index.duplicated(keep="first")]
    # "Total" in the 2023 files is the sum of the six sources; it is not demand. Record how far
    # apart they are, because the gap (plants' own use, exchanges, losses) is the closure residual.
    full = out.dropna(subset=SUPPLY)
    gap = full[SUPPLY].sum(axis=1) - full["demand"]
    quality["supply_minus_demand_mw_2023"] = {
        "median": round(float(gap.median()), 1),
        "p5": round(float(np.percentile(gap, 5)), 1),
        "p95": round(float(np.percentile(gap, 95)), 1),
        "corr_with_coal": round(float(np.corrcoef(gap, full["coal"])[0, 1]), 3),
    }
    out.reset_index().to_parquet(C.PROCESSED / "in_hourly.parquet", index=False)
    (C.PROCESSED / "in_quality.json").write_text(json.dumps(quality, indent=2))
    return out.reset_index()


def load() -> pd.DataFrame:
    p = C.PROCESSED / "in_hourly.parquet"
    return pd.read_parquet(p) if p.exists() else pd.DataFrame()
