"""Logging and a RAM-aware parallel map."""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta

from . import config as C
from .resources import guard

_CONFIGURED = False


def setup_logging(name: str = "run") -> logging.Logger:
    global _CONFIGURED
    if not _CONFIGURED:
        fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%H:%M:%S")
        root = logging.getLogger()
        root.setLevel(logging.INFO)
        sh = logging.StreamHandler(sys.stdout)
        sh.setFormatter(fmt)
        fh = logging.FileHandler(C.LOGS / f"{name}.log")
        fh.setFormatter(fmt)
        root.addHandler(sh)
        root.addHandler(fh)
        for noisy in ("urllib3", "fsspec", "asyncio", "h5py", "matplotlib"):
            logging.getLogger(noisy).setLevel(logging.WARNING)
        _CONFIGURED = True
    return logging.getLogger("after_sunset")


def days(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


SETTLED_AFTER_DAYS = 45  # publishers revise recent data; older months are fetched once


def settled(period_end: date, today: date | None = None) -> bool:
    """True when a period ended long enough ago that its cached copy need not be refreshed."""
    return period_end < (today or date.today()) - timedelta(days=SETTLED_AFTER_DAYS)


def months(start: date, end: date) -> list[tuple[date, date]]:
    """Calendar-month (first, last) pairs covering [start, end]."""
    out, cur = [], date(start.year, start.month, 1)
    while cur <= end:
        nxt = date(cur.year + (cur.month == 12), cur.month % 12 + 1, 1)
        out.append((max(cur, start), min(nxt - timedelta(days=1), end)))
        cur = nxt
    return out


def pmap(
    fn: Callable, items: Iterable, stage: str, *, max_workers: int | None = None, recheck_every: int = 25
) -> tuple[list, list]:
    """Run `fn` over items in threads, sized by free RAM, re-checking RAM as it goes.

    Returns (results, failures) where failures is a list of (item, error) pairs: a failed
    item is logged and skipped so one bad file never stops a whole stage.
    """
    items = list(items)
    log = logging.getLogger("after_sunset.pmap")
    results, failures = [], []
    done = 0
    while done < len(items):
        budget = guard(stage)
        workers = budget.workers if max_workers is None else min(max_workers, budget.workers)
        batch = items[done : done + recheck_every * max(1, workers)]
        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            futs = {ex.submit(fn, it): it for it in batch}
            for fut in as_completed(futs):
                it = futs[fut]
                try:
                    results.append(fut.result())
                except Exception as e:  # noqa: BLE001 - recorded per item, not fatal
                    failures.append((it, repr(e)))
                    log.warning("[%s] item %s failed: %s", stage, it, e)
        done += len(batch)
        log.info("[%s] %d/%d done, %d failed", stage, done, len(items), len(failures))
    return results, failures
