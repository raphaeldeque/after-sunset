"""Record what the frozen page was built from, and check it is still current.

GitHub Actions renders the site from site/_freeze without running any Python. A chapter, chart or data
file changed after the last local render would be published with the old text and numbers, silently.
So the page's last code cell calls write(), which stores the SHA-256 of every input the page's code
reads. `python site/stamp.py` compares that record with the files now in the repository and exits 1,
naming each file that differs. Standard library only: CI runs it before anything else is installed.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECORD = ROOT / "site" / "_freeze_sources.json"

# Everything the page's code reads (git pathspecs, from the repository root). Files git ignores are left
# out: they never reach GitHub, so CI could not compare them.
INPUTS = (
    "site/index.qmd",
    "site/_story",
    "site/charts.py",
    "site/art.py",
    "site/assets/imagery",
    "data/processed",
    "DATA_ISSUES.md",
    "DATA_LICENCES.md",
)

FIX = """Render the page on your computer, then commit the result:
  conda activate after-sunset
  python -m pipeline run --stage site
  git add -A && git commit -m "Render the page" && git push"""


def files(root: Path = ROOT) -> list[str]:
    """Input files git can see (tracked, or new and not ignored), relative to the repository root."""
    out = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", *INPUTS],
        cwd=root,
        capture_output=True,
        check=True,
    ).stdout.decode()
    return sorted({p for p in out.split("\0") if p and (root / p).is_file()})


def digest(paths: list[str], root: Path = ROOT) -> dict[str, str]:
    return {p: hashlib.sha256((root / p).read_bytes()).hexdigest() for p in paths}


def write(root: Path = ROOT, record: Path = RECORD) -> None:
    """Called by the page's last code cell, so it only runs when the code really executes."""
    record.write_text(json.dumps(digest(files(root), root), indent=1, sort_keys=True) + "\n")


def compare(recorded: dict[str, str], current: dict[str, str]) -> list[str]:
    """One line per file that differs; empty when the record matches."""
    out = []
    for p in sorted(recorded.keys() | current.keys()):
        if p not in current:
            out.append(f"  removed since the last render: {p}")
        elif p not in recorded:
            out.append(f"  new since the last render:     {p}")
        elif recorded[p] != current[p]:
            out.append(f"  changed since the last render: {p}")
    return out


def check(root: Path = ROOT, record: Path = RECORD) -> int:
    if not record.exists():
        print(f"No record of the last render ({record.name}).\n{FIX}")
        return 1
    diffs = compare(json.loads(record.read_text()), digest(files(root), root))
    if not diffs:
        print("The frozen page is current: no input changed since the last render.")
        return 0
    print("The frozen page (site/_freeze) is older than these inputs:")
    print("\n".join(diffs))
    print(FIX)
    return 1


if __name__ == "__main__":
    sys.exit(check())
