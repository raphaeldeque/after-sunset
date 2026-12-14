"""India: official Grid-India data, if reachable.

Grid-India publishes daily Power Supply Position (PSP) reports. Their contents could not be
checked here: on 10 Dec 2026 neither grid-india.in nor its web API answered from Brazil, and we
do not work around blocks. This module:

1. probes the official endpoints once per run and records the result;
2. counts any files placed by hand in data/manual/grid_india/. There is no parser yet: one
   would have to be written after seeing the real file layout.

Hourly data for India now comes from the NLDC SCADA readings deposited on Mendeley Data
(mendeley_india.py), which end on 24 Jun 2025. For Jan-Jun 2026 the India chapter quotes
Ember's published figures, labelled as such.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

import requests

from .. import config as C

log = logging.getLogger("after_sunset.grid_india")
ENDPOINTS = {
    "grid-india.in": "https://grid-india.in/en/reports/daily-psp-report",
    "webapi.grid-india.in": "https://webapi.grid-india.in/api/v1/file",
    "cea.nic.in": "https://cea.nic.in/",
    "npp.gov.in": "https://npp.gov.in/publishedReports",
}
STATUS = C.PROCESSED / "india_access_status.json"


def probe() -> dict:
    out = {"checked_utc": datetime.now(UTC).isoformat(timespec="seconds"), "endpoints": {}}
    for name, url in ENDPOINTS.items():
        try:
            r = requests.get(url, timeout=25, headers={"User-Agent": C.USER_AGENT})
            out["endpoints"][name] = {"status": r.status_code, "ok": r.ok}
        except requests.RequestException as e:
            out["endpoints"][name] = {"status": None, "ok": False, "error": type(e).__name__}
    manual = sorted(p.name for p in (C.MANUAL / "grid_india").glob("*.xls*"))
    out["manual_files"] = len(manual)
    out["mode"] = "manual_files" if manual else "ember_published_figures"
    STATUS.write_text(json.dumps(out, indent=2))
    log.info("India access: %s", out)
    return out
