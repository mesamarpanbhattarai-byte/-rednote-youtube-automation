from pathlib import Path

from src.critique import Provider, critique_script
from src.research import build_research_prompt
from src.viral_research import analyze_viral_videos, build_viral_brief, load_viral_patterns


def test_critic_prompt_has_audience_and_scene_rules():
    captured = {}

    def fake(prompt):
        captured["prompt"] = prompt
        return '{"score": 40, "good": [], "bad": ["[HOOK] weak opening"], "fix": ["rewrite hook"]}'

    critique_script("script", "transcript", [Provider("t", fake)])
    p = captured["prompt"].lower()
    assert "audience" in p
    assert "scene" in p and "voiceover" in p
    assert "cut" in p
    assert "[hook]" in p and "[pacing]" in p


def test_analyze_viral_videos_patterns():
    items = [
        {"id": "a", "title": "I Ran My School for a Day! Roblox Chaos", "viewCount": 900000, "likeCount": 45000, "duration_s": 55, "published_days_ago": 5, "tags": ["roblox", "school"]},
        {"id": "b", "title": "Roblox Girl Builds Dream House Fast", "viewCount": 600000, "likeCount": 20000, "duration_s": 58, "published_days_ago": 3, "tags": ["roblox", "house"]},
        {"id": "c", "title": "Funny Roblox Fails Compilation", "viewCount": 300000, "likeCount": 9000, "duration_s": 45, "published_days_ago": 10, "tags": ["roblox", "funny"]},
    ]
    patterns = analyze_viral_videos(items)
    assert patterns["count"] == 3
    assert 40 <= patterns["median_duration_s"] <= 65
    assert patterns["top_title_words"][0][0].lower() == "roblox"
    assert patterns["avg_daily_views"] > 10000


def test_build_viral_brief_and_load(tmp_path, monkeypatch):
    patterns = {"count": 2, "median_duration_s": 55, "avg_daily_views": 120000, "top_title_words": [["roblox", 2]], "best_publish_hours": [18, 19]}
    text = build_viral_brief(patterns)
    assert "viral" in text.lower()
    f = tmp_path / "viral-patterns.md"
    f.write_text(text, encoding="utf-8")
    assert "roblox" in load_viral_patterns(f).lower()
    assert load_viral_patterns(tmp_path / "missing.md") == ""


def test_research_prompt_includes_viral_patterns(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("viral-patterns.md").write_text("VIRAL PATTERN: titles under 50 chars with Roblox first.", encoding="utf-8")
    prompt = build_research_prompt("some script")
    assert "VIRAL PATTERN" in prompt
