"""RUN_REPORT.md: what ran, how it went, and the headline numbers, written after every full run.

Each section reads one output file. A missing or unreadable file gives a one-line note in the
report instead of stopping it, so the report always describes the state the run left behind.
"""

from __future__ import annotations

import csv
import json
import logging
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from . import config as C

log = logging.getLogger("after_sunset.report")
OUT = C.ROOT / "RUN_REPORT.md"
WINDOWS = {"h1_2023": "Jan-Jun 2023", "h1_2026": "Jan-Jun 2026", "last12": "Last 12 months"}


def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError) as e:
        log.warning("report: cannot read %s: %s", path.name, e)
        return None


def _git(*args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(C.ROOT), *args],
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )
    return out.stdout


def _git_head() -> str:
    """Last commit, flagged when tracked files differ from it (this report itself excepted)."""
    try:
        head = _git("log", "-1", "--format=%h %s").strip() or "no commits"
        changed = [
            line
            for line in _git("status", "--porcelain", "--untracked-files=no").splitlines()
            if not line.endswith(OUT.name)
        ]
        return f"{head} (plus uncommitted changes)" if changed else head
    except (OSError, subprocess.SubprocessError):
        return "git not available"


def _stages(status: dict) -> list[str]:
    if not status:
        return ["No stage has been recorded yet."]
    lines = [
        "| Stage | Status | Started (UTC) | Seconds | Free RAM at start (GB) | Lowest free RAM (GB) |",
        "|---|---|---|---:|---:|---:|",
    ]
    for name, r in status.items():
        lines.append(
            f"| {name} | {r.get('status', '?')} | {r.get('started_utc', '')} | {r.get('seconds', '')} "
            f"| {r.get('free_ram_gb_at_start', '')} | {r.get('min_free_ram_gb', '')} |"
        )
    errors = [f"- **{n}**: `{r['error']}`" for n, r in status.items() if r.get("error")]
    if errors:
        lines += ["", "Errors:", *errors]
    return lines


def _headlines(summary: dict | None) -> list[str]:
    if not summary:
        return ["summary.json is missing: run the metrics stage."]
    lines = [
        "| Grid | Window | Days | Mean demand (GW) | Evening climb (GW, % of demand) | Steepest 3 h (GW) |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for grid, wins in summary.items():
        for key, label in WINDOWS.items():
            x = wins.get(key)
            if not x:
                continue
            lines.append(
                f"| {grid} | {label} | {x['n_days']} | {x['mean_demand_mw'] / 1000:.1f} "
                f"| {x['duck_depth_mw'] / 1000:.1f} ({x['duck_depth_pct']:.0f}%) "
                f"| {x['evening_ramp_3h_mw'] / 1000:.1f} |"
            )
    return lines


def _validation(v: dict | None) -> list[str]:
    if not v:
        return ["validation.json is missing: run the validate stage."]
    lines = ["| Check | Window | Hours | Basis | Ours (%) | Ember (%) |", "|---|---|---|---|---:|---:|"]
    for r in v.get("ember_california", []) + v.get("ember_germany", []):
        lines.append(
            f"| {r['check']} | {r['window']} | {r['hours']} | {r['basis']} | {r['ours_pct']} "
            f"| {r.get('ember_pct', '')} |"
        )
    tw = v.get("two_ways", [])
    lines += [
        "",
        f"Computed two ways (pandas and DuckDB SQL): {sum(r['match'] for r in tw)} of {len(tw)} match.",
    ]
    rec = v.get("caiso_battery_record")
    if rec:
        lines.append(
            f"California battery record, {rec['day']}: {rec['max_battery_mw_5min']:,.0f} MW "
            f"at {rec['at_local']} (reported: {rec.get('reported', 'n/a')})."
        )
    return lines


def _manifest() -> list[str]:
    path = C.ROOT / "data" / "manifest.csv"
    try:
        with path.open(newline="") as f:
            rows = list(csv.DictReader(f))
    except FileNotFoundError:
        return ["data/manifest.csv is missing."]
    sizes = [int(r["bytes"]) for r in rows if (r.get("bytes") or "").isdigit()]
    statuses: dict[str, int] = {}
    for r in rows:
        statuses[r.get("status", "?")] = statuses.get(r.get("status", "?"), 0) + 1
    return [
        f"{len(rows)} download records, {sum(sizes) / 1e9:.2f} GB in total.",
        "By status: " + ", ".join(f"{k} {v}" for k, v in sorted(statuses.items())) + ".",
    ]


def _outputs() -> list[str]:
    lines = ["| File | Size (kB) | Modified (UTC) |", "|---|---:|---|"]
    for p in sorted((C.ROOT / "data" / "processed").glob("*")):
        if p.is_file():
            ts = datetime.fromtimestamp(p.stat().st_mtime, UTC).strftime("%Y-%m-%d %H:%M")
            lines.append(f"| {p.name} | {p.stat().st_size / 1000:,.0f} | {ts} |")
    return lines


def _tests() -> list[str]:
    path = C.LOGS / "pytest_last.txt"
    if not path.exists():
        return ["No saved test run. Run `pytest | tee logs/pytest_last.txt`."]
    tail = [ln for ln in path.read_text().splitlines() if ln.strip()][-1:]
    return [f"Last saved test run: `{tail[0] if tail else 'empty'}`"]


def build(status: dict | None = None) -> Path:
    """Write RUN_REPORT.md from the stage status and the processed outputs."""
    proc = C.ROOT / "data" / "processed"
    parts = [
        "# Run report",
        "",
        f"Written {datetime.now(UTC):%Y-%m-%d %H:%M} UTC by `python -m pipeline run`. "
        f"Code version: {_git_head()}.",
        "",
        "## Stages",
        "",
        *_stages(status or {}),
        "",
        "## Headline numbers",
        "",
        *_headlines(_read_json(proc / "summary.json")),
        "",
        "## Checks against Ember and other sources",
        "",
        *_validation(_read_json(proc / "validation.json")),
        "",
        "## Downloads",
        "",
        *_manifest(),
        "",
        "## Tests",
        "",
        *_tests(),
        "",
        "## Output files",
        "",
        *_outputs(),
        "",
    ]
    OUT.write_text("\n".join(parts))
    log.info("wrote %s", OUT)
    return OUT
