"""INPE Brazil Data Cube STAC: GL1.2 daily solar irradiance and GOES-19 imagery.

GL1.2 (Ceballos et al. 2004; validated by Porfirio et al. 2020) is INPE's operational
satellite model of surface solar irradiance over South America. The STAC catalogue publishes
daily means (W/m2) on a 0.04 degree grid. GOES-19 Cloud and Moisture Imagery (CMI) is
published every 10 minutes, one NetCDF per band.
"""

from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path

from .. import config as C
from ..manifest import fetch, get_json
from ..util import days, months, pmap

log = logging.getLogger("after_sunset.inpe")
GL_DIR = C.RAW / "inpe" / "gl_daily"
CMI_DIR = C.RAW / "inpe" / "goes19_cmi"


def sha256_from_multihash(mh: str | None) -> str | None:
    """STAC `checksum:multihash` -> hex SHA-256. '1220' = sha2-256, 32 bytes. Else None."""
    if mh and mh.startswith("1220") and len(mh) == 68:
        return mh[4:].lower()
    return None


def dedupe(items: list[dict]) -> list[dict]:
    """Keep the first item per id. Page-based listings can repeat items across pages."""
    seen: set[str] = set()
    out = [it for it in items if not (it["id"] in seen or seen.add(it["id"]))]
    if len(out) < len(items):
        log.warning("STAC listing repeated %d items; kept %d unique", len(items) - len(out), len(out))
    return out


def list_items(collection: str, start: str, end: str, limit: int = 500) -> list[dict]:
    """All STAC items in [start, end] (ISO datetimes), following `next` links, deduplicated."""
    url = f"{C.INPE_STAC}/collections/{collection}/items"
    params: dict | None = {"datetime": f"{start}/{end}", "limit": limit}
    items: list[dict] = []
    while url:
        d = get_json(url, params=params)
        items.extend(d.get("features", []))
        nxt = [lk for lk in d.get("links", []) if lk.get("rel") == "next"]
        url, params = (nxt[0]["href"], None) if nxt else (None, None)
    return dedupe(items)


def gl_daily(start: date, end: date) -> list[Path]:
    """Download GL1.2 daily-mean NetCDF files for [start, end]. Returns local paths.

    The catalogue is listed one month at a time (one page each), because a long paged
    listing repeated some days. Days the catalogue does not have are logged and written
    to gl_daily/catalogue_gaps.json.
    """
    items: list[dict] = []
    for a, b in months(start, end):
        items += list_items(C.GL_COLLECTION, f"{a}T00:00:00Z", f"{b}T23:59:59Z", limit=100)
    items = dedupe(items)
    listed = {it["properties"]["datetime"][:10] for it in items}
    gaps = [str(d) for d in days(start, end) if str(d) not in listed]
    GL_DIR.mkdir(parents=True, exist_ok=True)
    (GL_DIR / "catalogue_gaps.json").write_text(json.dumps(gaps, indent=1))
    log.info(
        "GL1.2: %d daily items between %s and %s; %d days not in the catalogue: %s",
        len(items),
        start,
        end,
        len(gaps),
        gaps[:10],
    )

    def one(item: dict) -> Path:
        asset = item["assets"]["dswrf_daily_mean"]
        day = item["properties"]["datetime"][:10]
        dest = GL_DIR / day[:4] / f"gl_{day}.nc"
        return fetch(
            asset["href"],
            dest,
            min_bytes=100_000,
            timeout=180,
            expect_sha256=sha256_from_multihash(asset.get("checksum:multihash")),
        )

    paths, failed = pmap(one, items, "inpe_gl_download", max_workers=6)
    if failed:
        log.warning("GL1.2: %d files failed: %s", len(failed), failed[:3])
    return sorted(paths)


def cmi_frames(day: date, hours_utc: list[str], band: str = "B02_1km") -> list[Path]:
    """Download GOES-19 CMI files for one band at given UTC times (HHMM) on `day`."""
    start, end = f"{day}T00:00:00Z", f"{day}T23:59:59Z"
    items = list_items(C.CMI_COLLECTION, start, end, limit=200)
    wanted = {f"{day:%Y%m%d}{hhmm}" for hhmm in hours_utc}
    chosen = [it for it in items if it["id"][-12:] in wanted]
    log.info("CMI %s %s: %d of %d wanted frames listed", day, band, len(chosen), len(wanted))

    def one(item: dict) -> Path:
        href = item["assets"][band]["href"]
        dest = CMI_DIR / f"{day}" / band / Path(href).name
        return fetch(href, dest, min_bytes=1_000_000, timeout=600)

    paths, _ = pmap(one, chosen, "inpe_cmi_download", max_workers=3)
    return sorted(paths)
