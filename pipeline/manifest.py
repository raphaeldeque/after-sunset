"""Cached, logged downloads.

Every file we fetch is written atomically, hashed (SHA-256) and logged in data/manifest.csv
with its URL, size and fetch time. A file already on disk and in the manifest is not fetched
again, so every stage can be re-run safely (idempotent and resumable).
"""

from __future__ import annotations

import csv
import hashlib
import json
import logging
import os
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import requests

from . import config as C

log = logging.getLogger("after_sunset.manifest")
_LOCK = threading.Lock()
_FIELDS = ["url", "path", "bytes", "sha256", "fetched_utc", "status"]
_SESSION = threading.local()
_DEST_LOCKS: dict[str, threading.Lock] = {}


def _lock_for(dest: Path) -> threading.Lock:
    """One lock per destination file, so a repeated item is never downloaded twice at once."""
    with _LOCK:
        return _DEST_LOCKS.setdefault(str(dest.resolve()), threading.Lock())


def _session() -> requests.Session:
    s = getattr(_SESSION, "s", None)
    if s is None:
        s = requests.Session()
        s.headers.update({"User-Agent": C.USER_AGENT})
        _SESSION.s = s
    return s


def sha256(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def _known() -> dict[str, dict]:
    if not C.MANIFEST.exists():
        return {}
    with open(C.MANIFEST, newline="") as f:
        return {row["path"]: row for row in csv.DictReader(f)}


def _append(row: dict) -> None:
    with _LOCK:
        new = not C.MANIFEST.exists()
        with open(C.MANIFEST, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=_FIELDS)
            if new:
                w.writeheader()
            w.writerow(row)


def save_json(url: str, params: dict | None, data, dest: Path, status: int = 200) -> Path:
    """Write an API response to `dest` atomically and log it in the manifest like a download."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with _lock_for(dest):
        tmp = dest.with_name(f"{dest.name}.{os.getpid()}.{threading.get_ident()}.part")
        tmp.write_text(json.dumps(data))
        digest, n = sha256(tmp), tmp.stat().st_size
        tmp.replace(dest)
        full_url = requests.Request("GET", url, params=params).prepare().url
        _append(
            {
                "url": full_url,
                "path": rel(dest),
                "bytes": n,
                "sha256": digest,
                "fetched_utc": datetime.now(UTC).isoformat(timespec="seconds"),
                "status": status,
            }
        )
    return dest


def rel(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(C.ROOT))
    except ValueError:
        return str(path)


def fetch(
    url: str,
    dest: Path,
    *,
    params: dict | None = None,
    headers: dict | None = None,
    retries: int = 4,
    backoff: float = 2.0,
    timeout: float = 120,
    min_bytes: int = 1,
    refresh: bool = False,
    expect_sha256: str | None = None,
) -> Path:
    """Download `url` to `dest` once. Returns the path. Raises after `retries` failures.

    Safe under threads and parallel processes: one lock per destination, and a temporary
    file name unique to this process and thread. The hash is taken from the temporary file
    before the rename, so the manifest always describes the bytes this call wrote.
    With `expect_sha256` (the publisher's checksum), a file whose logged hash differs is
    fetched again, and a download that does not match is retried, then rejected.
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with _lock_for(dest):
        row = _known().get(rel(dest))
        if dest.exists() and not refresh and row and (not expect_sha256 or row["sha256"] == expect_sha256):
            return dest
        last_err: Exception | None = None
        tmp = dest.with_name(f"{dest.name}.{os.getpid()}.{threading.get_ident()}.part")
        for attempt in range(1, retries + 1):
            try:
                r = _session().get(url, params=params, headers=headers, timeout=timeout, stream=True)
                if r.status_code == 404:
                    raise FileNotFoundError(f"404 for {r.url}")
                r.raise_for_status()
                n = 0
                with open(tmp, "wb") as f:
                    for block in r.iter_content(1 << 20):
                        f.write(block)
                        n += len(block)
                if n < min_bytes:
                    raise ValueError(f"too small ({n} bytes) from {r.url}")
                digest = sha256(tmp)
                if expect_sha256 and digest != expect_sha256:
                    raise ValueError(f"checksum mismatch for {r.url}")
                tmp.replace(dest)
                _append(
                    {
                        "url": r.url,
                        "path": rel(dest),
                        "bytes": n,
                        "sha256": digest,
                        "fetched_utc": datetime.now(UTC).isoformat(timespec="seconds"),
                        "status": r.status_code,
                    }
                )
                return dest
            except FileNotFoundError:
                raise
            except (requests.RequestException, OSError, ValueError) as e:  # network, 5xx, short or bad body
                last_err = e
                tmp.unlink(missing_ok=True)
                wait = backoff**attempt
                log.warning("fetch failed (%s/%s) %s: %s; retry in %.0fs", attempt, retries, url, e, wait)
                time.sleep(wait)
        raise RuntimeError(f"giving up on {url}: {last_err}")


def verify(prefix: str = "") -> dict[str, list[str]]:
    """Re-hash every manifest file under `prefix` (relative path). Returns problems by kind.

    'missing': in the manifest, not on disk. 'mismatch': bytes differ from the logged hash.
    Only the newest manifest row per path counts.
    """
    out: dict[str, list[str]] = {"missing": [], "mismatch": [], "ok": []}
    for path, row in sorted(_known().items()):
        if not path.startswith(prefix):
            continue
        p = C.ROOT / path
        if not p.exists():
            out["missing"].append(path)
        elif sha256(p) != row["sha256"]:
            out["mismatch"].append(path)
        else:
            out["ok"].append(path)
    return out


def forget(paths: list[str], delete: bool = True) -> int:
    """Drop manifest rows for `paths` (and the files), so the next run fetches them again.

    Rewrites manifest.csv: run it only when no other download process is running.
    """
    drop = set(paths)
    with _LOCK:
        with open(C.MANIFEST, newline="") as f:
            rows = list(csv.DictReader(f))
        keep = [r for r in rows if r["path"] not in drop]
        tmp = C.MANIFEST.with_suffix(".csv.tmp")
        with open(tmp, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=_FIELDS)
            w.writeheader()
            w.writerows(keep)
        tmp.replace(C.MANIFEST)
    if delete:
        for p in drop:
            (C.ROOT / p).unlink(missing_ok=True)
    log.info("forgot %d manifest rows (%d paths)", len(rows) - len(keep), len(drop))
    return len(rows) - len(keep)


def get_json(
    url: str, *, params: dict | None = None, timeout: float = 60, retries: int = 5, polite_delay: float = 0.0
):
    """Small JSON API call with retries (not cached; callers cache the parsed result).

    HTTP 429 (rate limit) waits for the server's Retry-After, or 15 s, 30 s, 60 s, ...
    """
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            if polite_delay:
                time.sleep(polite_delay)
            r = _session().get(url, params=params, timeout=timeout)
            if r.status_code == 429:
                wait = float(r.headers.get("Retry-After") or 15 * 2 ** (attempt - 1))
                log.warning("429 from %s; waiting %.0fs (attempt %d)", url, wait, attempt)
                time.sleep(min(wait, 300))
                last_err = RuntimeError("429 Too Many Requests")
                continue
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError) as e:  # network, 5xx, bad JSON
            last_err = e
            time.sleep(2.0**attempt)
    raise RuntimeError(f"giving up on {url}: {last_err}")
