"""RUN_REPORT.md: every section is written, and a failed stage shows its error."""

from pipeline import report


def test_report_lists_stages_and_errors(tmp_path, monkeypatch):
    out = tmp_path / "RUN_REPORT.md"
    monkeypatch.setattr(report, "OUT", out)
    status = {
        "metrics": {"status": "ok", "seconds": 3.4, "free_ram_gb_at_start": 14.4, "min_free_ram_gb": 14.3},
        "imagery": {"status": "failed", "seconds": 1.0, "error": "RuntimeError('no frames')"},
    }
    report.build(status)
    text = out.read_text()
    for heading in ("## Stages", "## Headline numbers", "## Checks against Ember", "## Downloads"):
        assert heading in text
    assert "| metrics | ok |" in text
    assert "| imagery | failed |" in text
    assert "RuntimeError('no frames')" in text


def test_report_handles_missing_files(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "OUT", tmp_path / "RUN_REPORT.md")
    assert report._headlines(None) == ["summary.json is missing: run the metrics stage."]
    assert report._validation(None) == ["validation.json is missing: run the validate stage."]
    assert report._stages({}) == ["No stage has been recorded yet."]
