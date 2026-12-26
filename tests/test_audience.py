from pathlib import Path

from src.audience import build_brief, load_brief, loved_ranges
from src.channel_audit import diagnose_video
from src.rewrite import _rewrite_prompt
from src.transcribe import Segment


def test_loved_ranges_merge_high_retention():
    rows = [(0.0, 100.0), (0.1, 95.0), (0.2, 60.0), (0.3, 80.0), (0.4, 85.0), (0.5, 50.0)]
    # ratios as percentages here for readability; function takes 0-100 or 0-1 consistently via threshold param
    ranges = loved_ranges(rows, threshold=75.0)
    assert ranges == [(0.0, 0.1), (0.3, 0.4)]


def test_build_brief_contains_loved_skips_and_fixes():
    retention = {
        "vid1": {
            "title": "Principal Day",
            "duration_s": 174,
            "rows": [(0.0, 1.0), (0.25, 0.9), (0.5, 0.55), (0.75, 0.5), (1.0, 0.4)],
        }
    }
    metrics = {"vid1": {"views": 5000, "impressions": 200000, "ctr": 8.0, "avg_view_pct": 30, "days_since_publish": 10}}
    brief = build_brief(retention, metrics)
    assert "Loved" in brief
    assert "Skipping" in brief
    assert "Fixes for next video" in brief
    assert "retention" in brief.lower()


def test_load_brief_missing_returns_empty(tmp_path):
    assert load_brief(tmp_path / "nope.md") == ""


def test_rewrite_prompt_includes_brief_when_present(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("audience-brief.md").write_text("AUDIENCE FIX: no slow middles, hook harder.", encoding="utf-8")
    prompt = _rewrite_prompt([Segment(0, 2, "hello world")])
    assert "AUDIENCE FIX" in prompt


def test_diagnose_fix_text_feeds_brief():
    # sanity: diagnose output used by brief builder has a concrete fix field
    d = diagnose_video({"views": 5000, "impressions": 200000, "ctr": 8.0, "avg_view_pct": 22, "days_since_publish": 10})
    assert d["fix"]
