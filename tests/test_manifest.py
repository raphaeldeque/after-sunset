"""Downloads: one fetch per file under threads, honest hashes, integrity check, STAC dedupe."""

import hashlib
import threading
import time

import pytest

from pipeline import config as C
from pipeline import manifest as M
from pipeline.sources.inpe_stac import dedupe, sha256_from_multihash

PAYLOAD = bytes(range(256)) * 400  # 102,400 bytes


class FakeResp:
    status_code = 200

    def __init__(self, url):
        self.url = url

    def raise_for_status(self):
        pass

    def iter_content(self, n):
        for i in range(0, len(PAYLOAD), 4096):
            time.sleep(0.0005)  # slow enough for threads to overlap
            yield PAYLOAD[i : i + 4096]


class FakeSession:
    def __init__(self):
        self.calls = 0
        self.lock = threading.Lock()

    def get(self, url, **kw):
        with self.lock:
            self.calls += 1
        return FakeResp(url)


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "ROOT", tmp_path)
    monkeypatch.setattr(C, "MANIFEST", tmp_path / "manifest.csv")
    sess = FakeSession()
    monkeypatch.setattr(M, "_session", lambda: sess)
    return tmp_path, sess


def test_same_file_from_many_threads_is_fetched_once(sandbox):
    root, sess = sandbox
    dest = root / "raw" / "a.nc"
    errors = []

    def go():
        try:
            M.fetch("https://example.org/a.nc", dest)
        except Exception as e:  # noqa: BLE001 - collected; the assertion below reports it
            errors.append(e)

    threads = [threading.Thread(target=go) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert sess.calls == 1
    assert dest.read_bytes() == PAYLOAD
    assert list(dest.parent.glob("*.part")) == []
    check = M.verify()
    assert check["ok"] == ["raw/a.nc"] and not check["mismatch"] and not check["missing"]


def test_verify_finds_corruption_and_forget_allows_refetch(sandbox):
    root, sess = sandbox
    dest = M.fetch("https://example.org/b.nc", root / "raw" / "b.nc")
    dest.write_bytes(b"\0" * 10 + PAYLOAD[10:])  # same size, different bytes
    assert M.verify()["mismatch"] == ["raw/b.nc"]
    assert M.forget(["raw/b.nc"]) == 1
    assert not dest.exists()
    M.fetch("https://example.org/b.nc", dest)
    assert sess.calls == 2
    assert M.verify()["ok"] == ["raw/b.nc"]


def test_publisher_checksum_refetches_and_rejects(sandbox):
    root, sess = sandbox
    good = hashlib.sha256(PAYLOAD).hexdigest()
    dest = root / "raw" / "c.nc"
    M.fetch("https://example.org/c.nc", dest, expect_sha256=good)
    M.fetch("https://example.org/c.nc", dest, expect_sha256=good)  # cached, hash agrees
    assert sess.calls == 1
    # A logged hash that disagrees with the publisher's (as after the race) forces a new download.
    text = C.MANIFEST.read_text().replace(good, "e" * 64)
    C.MANIFEST.write_text(text)
    M.fetch("https://example.org/c.nc", dest, expect_sha256=good)
    assert sess.calls == 2
    assert M._known()["raw/c.nc"]["sha256"] == good
    bad = root / "raw" / "d.nc"
    with pytest.raises(RuntimeError, match="checksum mismatch"):
        M.fetch("https://example.org/d.nc", bad, expect_sha256="0" * 64, retries=2, backoff=0.01)
    assert not bad.exists() and list(bad.parent.glob("*.part")) == []


def test_multihash_parser():
    assert sha256_from_multihash("1220" + "AB" * 32) == "ab" * 32
    assert sha256_from_multihash("1114" + "ab" * 20) is None  # sha1: not used
    assert sha256_from_multihash(None) is None


def test_dedupe_keeps_first_of_each_id():
    items = [{"id": "d1", "v": 1}, {"id": "d2"}, {"id": "d1", "v": 2}, {"id": "d3"}]
    out = dedupe(items)
    assert [it["id"] for it in out] == ["d1", "d2", "d3"]
    assert out[0]["v"] == 1


def test_save_json_logs_full_url_and_hash(sandbox):
    import json

    root, _ = sandbox
    dest = root / "raw" / "api" / "x.json"
    M.save_json("https://api.example.org/data", {"country": "de", "start": "2026-01-01"}, {"a": [1, 2]}, dest)
    assert json.loads(dest.read_text()) == {"a": [1, 2]}
    row = M._known()["raw/api/x.json"]
    assert row["url"] == "https://api.example.org/data?country=de&start=2026-01-01"
    assert row["sha256"] == hashlib.sha256(dest.read_bytes()).hexdigest()
    assert int(row["bytes"]) == dest.stat().st_size
    assert not list(dest.parent.glob("*.part"))  # no temporary file left behind


def test_settled_months():
    from datetime import date

    from pipeline.util import settled

    today = date(2026, 12, 10)
    assert settled(date(2026, 10, 25), today)  # ended 46 days ago
    assert not settled(date(2026, 10, 31), today)  # ended 40 days ago: refetch, may be revised
