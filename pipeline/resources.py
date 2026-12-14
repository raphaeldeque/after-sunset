"""RAM and disk guard.

The pipeline often shares a laptop with a browser and other programs, and a small swap file
leaves no room when memory runs out. So every heavy step asks this module first:

* ``guard(stage)`` before a heavy stage: waits while free RAM is below the threshold, then
  returns a ``Budget`` sized from what is free *now* (threads, workers, duckdb memory).
* ``checkpoint(stage)`` inside long loops: a cheap re-check every N iterations.

Nothing here caps the project at a fixed size. If memory stays low for too long, the stage
continues in low-memory mode (one worker, small batches) instead of failing.
"""

from __future__ import annotations

import logging
import os
import shutil
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass

import psutil

log = logging.getLogger("after_sunset.resources")

GB = 1024**3
MIN_FREE_RAM_GB = float(os.environ.get("AS_MIN_FREE_RAM_GB", "3.0"))
WAIT_SECONDS = float(os.environ.get("AS_RAM_WAIT_SECONDS", "30"))
MAX_WAIT_MINUTES = float(os.environ.get("AS_RAM_MAX_WAIT_MIN", "10"))
MIN_FREE_DISK_GB = float(os.environ.get("AS_MIN_FREE_DISK_GB", "20"))
DUCKDB_FRACTION = 0.6  # share of *currently available* RAM given to duckdb


@dataclass(frozen=True)
class Snapshot:
    available_gb: float
    total_gb: float
    swap_used_gb: float
    disk_free_gb: float
    cpu_count: int


@dataclass(frozen=True)
class Budget:
    stage: str
    available_gb: float
    swap_used_gb: float
    disk_free_gb: float
    threads: int
    workers: int
    duckdb_memory_gb: float
    low_memory: bool
    waited_s: float


# Lowest free RAM seen per stage, for RUN_REPORT.md.
_MIN_SEEN: dict[str, float] = {}


def snapshot(path: str | os.PathLike = ".") -> Snapshot:
    vm = psutil.virtual_memory()
    sw = psutil.swap_memory()
    du = shutil.disk_usage(path)
    return Snapshot(
        available_gb=vm.available / GB,
        total_gb=vm.total / GB,
        swap_used_gb=sw.used / GB,
        disk_free_gb=du.free / GB,
        cpu_count=os.cpu_count() or 1,
    )


def plan_budget(stage: str, snap: Snapshot, low_memory: bool, waited_s: float = 0.0) -> Budget:
    """Pure function: turn a memory snapshot into worker/thread/memory settings."""
    if low_memory:
        threads, workers = 1, 1
        duck = max(0.5, min(1.0, snap.available_gb * 0.3))
    else:
        threads = max(1, snap.cpu_count - 2)
        # Roughly one parallel download/decoder per 1.5 GB free, never above threads.
        workers = int(max(1, min(threads, snap.available_gb // 1.5)))
        duck = max(1.0, round(snap.available_gb * DUCKDB_FRACTION, 1))
    return Budget(
        stage=stage,
        available_gb=round(snap.available_gb, 2),
        swap_used_gb=round(snap.swap_used_gb, 2),
        disk_free_gb=round(snap.disk_free_gb, 1),
        threads=threads,
        workers=workers,
        duckdb_memory_gb=round(duck, 1),
        low_memory=low_memory,
        waited_s=round(waited_s, 1),
    )


def guard(
    stage: str,
    *,
    path: str | os.PathLike = ".",
    need_disk_gb: float = 0.0,
    read: Callable[[str | os.PathLike], Snapshot] = snapshot,
    sleep: Callable[[float], None] = time.sleep,
    min_free_gb: float | None = None,
    max_wait_min: float | None = None,
) -> Budget:
    """Wait for enough free RAM, check disk, and return a budget sized for this moment."""
    min_free = MIN_FREE_RAM_GB if min_free_gb is None else min_free_gb
    max_wait = MAX_WAIT_MINUTES if max_wait_min is None else max_wait_min
    waited = 0.0
    snap = read(path)
    while snap.available_gb < min_free and waited < max_wait * 60:
        log.warning(
            "[%s] only %.1f GB RAM free (< %.1f GB). Pausing %ss so other apps keep working.",
            stage,
            snap.available_gb,
            min_free,
            WAIT_SECONDS,
        )
        sleep(WAIT_SECONDS)
        waited += WAIT_SECONDS
        snap = read(path)
    low = snap.available_gb < min_free
    if low:
        log.warning("[%s] RAM still low after %.0f min: continuing in low-memory mode.", stage, waited / 60)
    if need_disk_gb and snap.disk_free_gb - need_disk_gb < MIN_FREE_DISK_GB:
        raise OSError(
            f"[{stage}] not enough disk: {snap.disk_free_gb:.1f} GB free, "
            f"needs {need_disk_gb:.1f} GB plus a {MIN_FREE_DISK_GB:.0f} GB margin"
        )
    budget = plan_budget(stage, snap, low, waited)
    _MIN_SEEN[stage] = min(_MIN_SEEN.get(stage, float("inf")), budget.available_gb)
    log.info("[%s] resources: %s", stage, asdict(budget))
    return budget


def checkpoint(stage: str, i: int, every: int = 20, **kw) -> Budget | None:
    """Call inside loops; re-checks RAM every `every` iterations (and pauses if needed)."""
    if i % every:
        return None
    return guard(stage, **kw)


def min_seen() -> dict[str, float]:
    return dict(_MIN_SEEN)


def duckdb_connect(budget: Budget):
    """A duckdb connection limited to this moment's budget."""
    import duckdb

    con = duckdb.connect()
    con.execute(f"SET memory_limit='{budget.duckdb_memory_gb}GB'")
    con.execute(f"SET threads={budget.threads}")
    return con
