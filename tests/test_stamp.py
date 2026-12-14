"""The frozen-page record: it must notice any input changed, added or removed after the render."""

import importlib.util
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("stamp", ROOT / "site" / "stamp.py")
stamp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(stamp)


def test_compare_names_each_difference():
    old = {"a.qmd": "1", "b.csv": "2", "c.json": "3"}
    new = {"a.qmd": "1", "b.csv": "X", "d.json": "4"}
    lines = stamp.compare(old, new)
    assert lines == [
        "  changed since the last render: b.csv",
        "  removed since the last render: c.json",
        "  new since the last render:     d.json",
    ]
    assert stamp.compare(old, dict(old)) == []


def test_record_then_check_in_a_git_repo(tmp_path, capsys):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text("data/processed/big.npz\n")
    for rel, text in {
        "site/index.qmd": "page",
        "site/_story/01.qmd": "chapter",
        "data/processed/x.json": "{}",
        "data/processed/big.npz": "ignored by git",
        "README.md": "not an input",
    }.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text)
    record = tmp_path / "site" / "_freeze_sources.json"

    stamp.write(tmp_path, record)
    assert stamp.check(tmp_path, record) == 0
    assert "big.npz" not in record.read_text()

    (tmp_path / "README.md").write_text("edited, but the page does not read it")
    assert stamp.check(tmp_path, record) == 0

    (tmp_path / "site" / "_story" / "01.qmd").write_text("chapter, edited")
    assert stamp.check(tmp_path, record) == 1
    assert "changed since the last render: site/_story/01.qmd" in capsys.readouterr().out


def test_no_record_fails(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    assert stamp.check(tmp_path, tmp_path / "missing.json") == 1
