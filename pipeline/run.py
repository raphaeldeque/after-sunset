"""One entry point for the whole pipeline.

    python -m pipeline run --all
    python -m pipeline run --stage ingest --only eia,ons
    python -m pipeline run --stage report

Every stage is idempotent (cached downloads, overwritten outputs) and isolated: a failed
stage is recorded in RUN_REPORT.md and independent stages still run.
"""

from __future__ import annotations

import argparse
import json
import logging
import time
import traceback
from datetime import UTC, date, datetime

from . import config as C
from .resources import guard, min_seen
from .util import days, setup_logging

log = logging.getLogger("after_sunset.run")
STATUS_FILE = C.LOGS / "stage_status.json"


# ---------------------------------------------------------------- ingest sub-steps
def ingest_ons():
    from .sources import ons

    ons.download_balanco([2023, 2024, 2025, 2026])
    ons.download_carga(date(2023, 5, 1), C.LAST12.end)


def ingest_ons_coff():
    from .sources import ons

    ons.download_coff(C.COFF_START, C.LAST12.end)
    ons.download_coff_detail(C.COFF_DETAIL_MONTH)


def ingest_caiso():
    from .sources import caiso

    ds = days(C.H1_2023.start, C.H1_2023.end) + days(C.LAST12.start, C.LAST12.end)
    caiso.download(ds)


def ingest_eia():
    from .sources import eia930

    eia930.download(
        [
            (2023, "Jan_Jun"),
            (2024, "Jan_Jun"),
            (2025, "Jan_Jun"),
            (2025, "Jul_Dec"),
            (2026, "Jan_Jun"),
            (2026, "Jul_Dec"),
        ]
    )


def ingest_germany():
    from .sources import energy_charts, smard

    for w in (C.H1_2023, C.H1_2024, C.H1_2025, C.LAST12):
        energy_charts.download(w.start, w.end, "public_power")
        energy_charts.download(w.start, w.end, "total_power")
    smard.download(C.H1_2026.start, C.H1_2026.end)


def ingest_ember():
    from .sources import ember

    ember.download()


def ingest_aneel():
    from .sources import aneel

    aneel.download_siga()
    aneel.download_gd()


def ingest_inpe():
    from .sources import inpe_stac

    guard("inpe_gl", need_disk_gb=5)
    inpe_stac.gl_daily(C.WEATHER.start, C.WEATHER.end)


def ingest_india():
    from .sources import grid_india, mendeley_india

    grid_india.probe()  # the official endpoints, recorded once per run
    guard("ingest_india_mendeley", need_disk_gb=2)
    mendeley_india.download()
    mendeley_india.build_hourly()


INGEST = {
    "ons": ingest_ons,
    "ons_coff": ingest_ons_coff,
    "caiso": ingest_caiso,
    "eia": ingest_eia,
    "germany": ingest_germany,
    "ember": ingest_ember,
    "aneel": ingest_aneel,
    "inpe": ingest_inpe,
    "india": ingest_india,
}


def stage_ingest(only: list[str] | None = None):
    failed = {}
    for name, fn in INGEST.items():
        if only and name not in only:
            continue
        guard(f"ingest_{name}")
        t0 = time.time()
        try:
            fn()
            log.info("ingest %s done in %.0fs", name, time.time() - t0)
        except Exception as e:  # noqa: BLE001 - by design: record the failure, run the other sources
            failed[name] = repr(e)
            log.error("ingest %s FAILED: %s\n%s", name, e, traceback.format_exc())
    if failed:
        raise RuntimeError(f"ingest sub-steps failed: {failed}")


# ---------------------------------------------------------------- later stages
def stage_harmonise(only=None):
    from . import harmonise

    harmonise.build()


def stage_metrics(only=None):
    from . import metrics

    metrics.build()


def stage_regions(only=None):
    from . import regions

    regions.build()


def stage_curtailment(only=None):
    from . import curtailment

    curtailment.build()


def stage_geo(only=None):
    from . import geo

    guard("geo", need_disk_gb=1)
    geo.build()


def stage_seasons(only=None):
    from . import seasons

    seasons.build()


def stage_context(only=None):
    from . import context

    context.build()


def stage_weather(only=None):
    from . import weather

    weather.build()


def stage_imagery(only=None):
    from . import imagery

    imagery.build()


def stage_validate(only=None):
    from . import validate

    validate.build()


def stage_site(only=None):
    """Render the Quarto site. Needs the conda env active (it sets QUARTO_SHARE_PATH).

    A project render reuses frozen output while index.qmd itself is unchanged, even when a chapter it
    includes or the data changed. Rendering the page as a single document always runs its code
    (Quarto: "freeze controls whether execution occurs during global project renders"), which also
    refreshes site/_freeze_sources.json. The project render after it copies the site's resources.
    """
    import shutil
    import subprocess

    exe = shutil.which("quarto")
    if exe is None:
        raise RuntimeError("quarto not on PATH: activate the after-sunset environment first")
    site = C.ROOT / "site"
    subprocess.run(
        [exe, "render", "index.qmd", "--execute-daemon-restart"], cwd=site, check=True, timeout=1800
    )
    subprocess.run([exe, "render"], cwd=site, check=True, timeout=1800)


def stage_report(only=None):
    from . import report

    report.build(load_status())


STAGES = {
    "ingest": stage_ingest,
    "harmonise": stage_harmonise,
    "metrics": stage_metrics,
    "regions": stage_regions,
    "curtailment": stage_curtailment,
    "geo": stage_geo,
    "seasons": stage_seasons,
    "context": stage_context,
    "weather": stage_weather,
    "imagery": stage_imagery,
    "validate": stage_validate,
    "site": stage_site,
    "report": stage_report,
}


def load_status() -> dict:
    return json.loads(STATUS_FILE.read_text()) if STATUS_FILE.exists() else {}


def save_status(st: dict) -> None:
    STATUS_FILE.write_text(json.dumps(st, indent=2, default=str))


def run(stages: list[str], only: list[str] | None = None) -> dict:
    status = load_status()
    for name in stages:
        b = guard(name)
        t0 = time.time()
        rec = {
            "started_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "free_ram_gb_at_start": b.available_gb,
        }
        try:
            STAGES[name](only)
            rec["status"] = "ok"
        except Exception as e:  # noqa: BLE001 - by design: record the failure, run independent stages
            rec["status"] = "failed"
            rec["error"] = repr(e)[:500]
            log.error("stage %s FAILED: %s\n%s", name, e, traceback.format_exc())
        rec["seconds"] = round(time.time() - t0, 1)
        rec["min_free_ram_gb"] = min_seen().get(name, b.available_gb)
        status[name] = rec
        save_status(status)
        log.info("stage %s: %s in %.0fs", name, rec["status"], rec["seconds"])
    return status


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m pipeline")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--all", action="store_true")
    r.add_argument("--stage", action="append", choices=list(STAGES))
    r.add_argument("--only", help="comma-separated ingest sources, e.g. caiso,ons")
    a = p.parse_args(argv)
    setup_logging("pipeline")
    stages = list(STAGES) if a.all else (a.stage or [])
    if a.all and "report" in stages:
        stages.remove("report")
        stages.append("report")
    only = a.only.split(",") if a.only else None
    st = run(stages, only)
    bad = [k for k in stages if st.get(k, {}).get("status") != "ok"]
    log.info("finished; failed stages: %s", bad or "none")
