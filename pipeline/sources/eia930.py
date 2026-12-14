"""EIA-930 hourly balancing-authority data (US public domain): our source for California.

The six-month bulk CSVs need no API key. Since 2025 they report "Battery Storage" and
"Pumped Storage" separately. Timestamps are hour-ending; we convert to hour-start UTC.
We read only the CISO rows and the columns we need, through duckdb.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

from .. import config as C
from ..manifest import fetch
from ..resources import duckdb_connect, guard

log = logging.getLogger("after_sunset.eia930")
DIR = C.RAW / "eia930"

COLS = {
    "Demand (MW) (Adjusted)": "demand",
    "Net Generation (MW) from Solar without Integrated Battery Storage (Adjusted)": "solar_a",
    "Net Generation (MW) from Solar with Integrated Battery Storage (Adjusted)": "solar_b",
    # EIA's own header misspells this column in the 2025-2026 files ("witho").
    "Net Generation (MW) from Solar witho Integrated Battery Storage (Adjusted)": "solar_b",
    # For CISO, batteries are reported here, not under Battery Storage (empty for CISO):
    # corr 0.999 with CAISO's Batteries series, median difference 5 MW (Jan-Jun 2026).
    "Net Generation (MW) from Other Fuel Sources (Adjusted)": "other",
    "Net Generation (MW) from Other Energy Storage (Adjusted)": "other_storage",
    "Net Generation (MW) from Unknown Energy Storage (Adjusted)": "unknown_storage",
    "Net Generation (MW) from Unknown Fuel Sources (Adjusted)": "unknown",
    "Net Generation (MW) from Geothermal (Adjusted)": "geothermal",
    "Net Generation (MW) from All Petroleum Products (Adjusted)": "oil",
    "Net Generation (MW) (Adjusted)": "net_generation",
    # Older files (2023 and before) use simpler names and no storage split.
    "Net Generation (MW) from Solar (Adjusted)": "solar_a",
    "Net Generation (MW) from Wind (Adjusted)": "wind_a",
    "Net Generation (MW) from Hydropower and Pumped Storage (Adjusted)": "hydro",
    "Net Generation (MW) from Wind without Integrated Battery Storage (Adjusted)": "wind_a",
    "Net Generation (MW) from Wind with Integrated Battery Storage (Adjusted)": "wind_b",
    "Net Generation (MW) from Battery Storage (Adjusted)": "battery",
    "Net Generation (MW) from Natural Gas (Adjusted)": "gas",
    "Net Generation (MW) from Nuclear (Adjusted)": "nuclear",
    "Net Generation (MW) from Hydropower Excluding Pumped Storage (Adjusted)": "hydro",
    "Net Generation (MW) from Pumped Storage  (Adjusted)": "pumped_storage",
    "Net Generation (MW) from Coal (Adjusted)": "coal",
    "Total Interchange (MW) (Adjusted)": "interchange",
}


def download(halves: list[tuple[int, str]]) -> list[Path]:
    out = []
    for y, half in halves:
        url = C.EIA930_BULK.format(y=y, half=half)
        out.append(
            fetch(
                url,
                DIR / f"EIA930_BALANCE_{y}_{half}.csv",
                min_bytes=1_000_000,
                refresh=(y >= 2026 and half == "Jul_Dec"),
            )
        )
    return out


# A schema change once emptied solar, wind and hydro without an error (DATA_ISSUES.md, 14).
CORE = ("demand", "net_generation", "interchange", "solar_a", "wind_a", "gas", "hydro", "other")


def check_core(part: pd.DataFrame, label: str) -> None:
    """Stop if a core column is missing or has no values at all for this area and file."""
    bad = [c for c in CORE if c not in part or part[c].isna().all()]
    if len(part) and bad:
        raise ValueError(f"EIA-930 {label}: core columns missing or empty: {bad}")


def load_ba(ba: str = "CISO") -> pd.DataFrame:
    files = sorted(DIR.glob("EIA930_BALANCE_*.csv"))
    if not files:
        return pd.DataFrame()
    con = duckdb_connect(guard("eia930_load"))
    frames = []
    for f in files:
        head = con.execute(f"SELECT * FROM read_csv_auto('{f}', all_varchar=true) LIMIT 0").df()
        present = {k: v for k, v in COLS.items() if k in head.columns}
        sel = ", ".join(f'"{k}" AS {v}' for k, v in present.items())
        q = (
            f'SELECT "UTC Time at End of Hour" AS utc_end, {sel} '
            f"FROM read_csv_auto('{f}', all_varchar=true) WHERE \"Balancing Authority\" = '{ba}'"
        )
        part = con.execute(q).df()
        check_core(part, f"{f.name} ({ba})")
        frames.append(part)
    con.close()
    df = pd.concat(frames, ignore_index=True)
    for c in df.columns:
        if c != "utc_end":
            df[c] = pd.to_numeric(df[c].str.replace(",", ""), errors="coerce")
    # EIA-930 stamps mark the end of the hour; we store hour-start like the other grids.
    end = pd.to_datetime(df["utc_end"], format="%m/%d/%Y %I:%M:%S %p", utc=True)
    df["ts_utc"] = end - pd.Timedelta(hours=1)
    df["solar"] = df[["solar_a", "solar_b"]].sum(axis=1, min_count=1) if "solar_b" in df else df["solar_a"]
    df["wind"] = df[["wind_a", "wind_b"]].sum(axis=1, min_count=1) if "wind_b" in df else df["wind_a"]
    keep = [
        "ts_utc",
        "demand",
        "net_generation",
        "interchange",
        "solar",
        "wind",
        "battery",
        "other",
        "other_storage",
        "unknown_storage",
        "unknown",
        "gas",
        "nuclear",
        "hydro",
        "pumped_storage",
        "coal",
        "oil",
        "geothermal",
    ]
    return df[[c for c in keep if c in df]].drop_duplicates("ts_utc").sort_values("ts_utc")
