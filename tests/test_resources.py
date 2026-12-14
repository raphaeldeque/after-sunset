"""The RAM guard waits while memory is low, then degrades instead of failing."""

import pytest

from pipeline import resources as R


def snap(avail, disk=100.0, cpus=12):
    return R.Snapshot(available_gb=avail, total_gb=19.0, swap_used_gb=0.0, disk_free_gb=disk, cpu_count=cpus)


def test_budget_scales_with_free_ram():
    big = R.plan_budget("s", snap(14.0), low_memory=False)
    small = R.plan_budget("s", snap(4.0), low_memory=False)
    assert big.threads == 10 and small.threads == 10  # cores minus 2
    assert big.workers > small.workers >= 1
    assert big.duckdb_memory_gb == pytest.approx(8.4, abs=0.1)  # 60% of free RAM
    assert small.duckdb_memory_gb == pytest.approx(2.4, abs=0.1)


def test_guard_waits_then_proceeds_when_ram_frees_up():
    readings = iter([snap(1.0), snap(2.0), snap(6.0)])
    sleeps = []
    b = R.guard("t", read=lambda p: next(readings), sleep=sleeps.append, min_free_gb=3.0, max_wait_min=10)
    assert len(sleeps) == 2  # paused twice, then RAM was free
    assert not b.low_memory and b.available_gb == 6.0


def test_guard_degrades_to_low_memory_after_timeout():
    sleeps = []
    b = R.guard("t", read=lambda p: snap(1.0), sleep=sleeps.append, min_free_gb=3.0, max_wait_min=1)
    assert b.low_memory and b.workers == 1 and b.threads == 1
    assert sum(sleeps) >= 60


def test_guard_refuses_download_without_disk_margin():
    with pytest.raises(OSError):
        R.guard("t", read=lambda p: snap(10.0, disk=22.0), sleep=lambda s: None, need_disk_gb=5)


def test_checkpoint_only_rechecks_every_n():
    assert R.checkpoint("t", 3, every=20) is None
