import json

from src.channel_audit import build_audit_report
from src.keeper import Keeper
from src.planner import build_content_plan, rank_styles, style_stats
from src.queue import load_queue


def test_queue_style_and_channel_prefixes(tmp_path):
    q = tmp_path / "queue.txt"
    q.write_text(
        "http://xhslink.com/o/PLAIN1\n"
        "[roblox] http://xhslink.com/o/ROBLOX1\n"
        "[funny] ch2: http://xhslink.com/o/FUNNY12\n"
        "ch3: [girls] http://xhslink.com/o/GIRLS12\n",
        encoding="utf-8",
    )
    items = load_queue(q)
    assert [(i.style, i.channel) for i in items] == [
        ("other", "main"),
        ("roblox", "main"),
        ("funny", "ch2"),
        ("girls", "ch3"),
    ]


def test_keeper_style_field(tmp_path):
    k = Keeper(path=tmp_path / "links-keeper.json")
    k.add_provided("http://xhslink.com/o/ROBLOX1", style="roblox")
    assert k.get("http://xhslink.com/o/ROBLOX1")["style"] == "roblox"


def test_rank_styles_rewards_views_and_retention():
    videos = [
        {"style": "roblox", "views": 10000, "ctr": 9.0, "avg_view_pct": 70},
        {"style": "roblox", "views": 5000, "ctr": 7.0, "avg_view_pct": 60},
        {"style": "funny", "views": 200, "ctr": 3.0, "avg_view_pct": 30},
    ]
    ranking = rank_styles(style_stats(videos))
    assert ranking[0]["style"] == "roblox"


def test_untried_style_gets_exploration_bonus():
    videos = [{"style": "roblox", "views": 100, "ctr": 4.0, "avg_view_pct": 40}]
    ranking = rank_styles(style_stats(videos))
    styles = {r["style"]: r for r in ranking}
    assert styles["girls"]["exploration_bonus"] > 0
    assert styles["roblox"]["exploration_bonus"] == 0


def test_content_plan_mentions_styles_and_topics():
    videos = [
        {"style": "roblox", "views": 8000, "ctr": 8.0, "avg_view_pct": 65, "publish_hour": 19},
        {"style": "funny", "views": 900, "ctr": 5.0, "avg_view_pct": 45, "publish_hour": 19},
    ]
    plan = build_content_plan(videos, days=3)
    assert "roblox" in plan.lower()
    assert "Slot 1" in plan
    assert "19:00" in plan or "best" in plan.lower()


def test_audit_report_includes_style():
    report = build_audit_report([{"title": "T", "style": "girls", "views": 100, "impressions": 5000, "ctr": 5.0, "avg_view_pct": 50, "days_since_publish": 3}])
    assert report["videos"][0]["style"] == "girls"
