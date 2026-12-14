"""One-off fix (10 Dec 2026): log API responses that were saved before the manifest covered them.

Until 10 Dec 2026 the Energy-Charts, ONS load API and SMARD downloads wrote JSON files without
a manifest row. This script adds one row per file: the request URL rebuilt from the file name
(the same rule the download code uses), the file's SHA-256 and size, its modification time as
the fetch time, and status "backfill" so these rows stay distinguishable from live downloads.

Run from the repository root:  python scripts/backfill_manifest_api_json.py
"""

from __future__ import annotations

import calendar
import re
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import config as C
from pipeline import manifest as M


def month_bounds(yyyymm: str) -> tuple[str, str]:
    y, m = int(yyyymm[:4]), int(yyyymm[4:])
    return f"{date(y, m, 1)}", f"{date(y, m, calendar.monthrange(y, m)[1])}"


def request_for(path: Path) -> tuple[str, dict | None] | None:
    parts = path.relative_to(C.RAW).parts
    if parts[0] == "energy_charts":
        mt = re.fullmatch(r"(\w+?)_(\w\w)_(\d{6})\.json", path.name)
        endpoint, country, ym = mt.groups()
        start, end = month_bounds(ym)
        return C.ENERGY_CHARTS.format(endpoint=endpoint), {"country": country, "start": start, "end": end}
    if parts[:2] == ("ons", "carga"):
        mt = re.fullmatch(r"carga_(\w+)_(\d{6})\.json", path.name)
        area, ym = mt.groups()
        start, end = month_bounds(ym)
        return C.ONS_CARGA_API, {"dat_inicio": start, "dat_fim": end, "cod_areacarga": area}
    if parts[0] == "smard":
        mt = re.fullmatch(r"(\d+)_(\w+)_(\w+)_(\d+)\.json", path.name)
        fid, region, res, ts = mt.groups()
        return C.SMARD.format(fid=fid, region=region, res=res, ts=ts), None
    return None


def main() -> None:
    known = M._known()
    added = 0
    for sub in ("energy_charts", "ons/carga", "smard"):
        for p in sorted((C.RAW / sub).rglob("*.json")):
            if M.rel(p) in known:
                continue
            req = request_for(p)
            if req is None:
                continue
            url, params = req
            M._append(
                {
                    "url": requests.Request("GET", url, params=params).prepare().url,
                    "path": M.rel(p),
                    "bytes": p.stat().st_size,
                    "sha256": M.sha256(p),
                    "fetched_utc": datetime.fromtimestamp(p.stat().st_mtime, UTC).isoformat(
                        timespec="seconds"
                    ),
                    "status": "backfill",
                }
            )
            added += 1
    print(f"added {added} manifest rows")


if __name__ == "__main__":
    main()
