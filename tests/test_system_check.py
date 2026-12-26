from src.channel_audit import best_upload_window, diagnose_video
from src.verifier import check_env_presence, keeper_consistency


def test_env_presence_reports_names_only():
    env = {"GEMINI_API_KEY": "x", "FISH_API_KEY": "", "OPENROUTER_API_KEY": "y"}
    result = check_env_presence(env, ["GEMINI_API_KEY", "FISH_API_KEY", "OPENROUTER_API_KEY", "GROQ_API_KEY"])
    assert result == {"GEMINI_API_KEY": True, "FISH_API_KEY": False, "OPENROUTER_API_KEY": True, "GROQ_API_KEY": False}


def test_keeper_consistency_flags_duplicate_youtube_ids():
    data = {"links": {
        "a": {"note_id": "a", "status": "uploaded", "youtube_id": "dup1"},
        "b": {"note_id": "b", "status": "uploaded", "youtube_id": "dup1"},
        "c": {"note_id": "c", "status": "provided", "youtube_id": None},
    }}
    issues = keeper_consistency(data)
    assert any("dup1" in i for i in issues)


def test_keeper_consistency_clean():
    data = {"links": {"a": {"note_id": "a", "status": "uploaded", "youtube_id": "x1"}}}
    assert keeper_consistency(data) == []


def test_diagnose_stuck_video_low_ctr():
    d = diagnose_video({"views": 50, "impressions": 5000, "ctr": 1.0, "avg_view_pct": 55, "days_since_publish": 10})
    assert "title" in d["issue"].lower() or "ctr" in d["issue"].lower()


def test_diagnose_retention_problem():
    d = diagnose_video({"views": 5000, "impressions": 200000, "ctr": 8.0, "avg_view_pct": 22, "days_since_publish": 10})
    assert "retention" in d["issue"].lower()


def test_diagnose_healthy_video():
    d = diagnose_video({"views": 5000, "impressions": 200000, "ctr": 8.0, "avg_view_pct": 65, "days_since_publish": 10})
    assert d["status"] == "healthy"


def test_best_upload_window_from_publish_hours():
    # Videos published at 18:00-20:00 get most views in this sample
    videos = [
        {"publish_hour": 19, "views": 9000},
        {"publish_hour": 20, "views": 7000},
        {"publish_hour": 9, "views": 300},
        {"publish_hour": 10, "views": 200},
    ]
    window = best_upload_window(videos)
    assert window["best_hours"]
    assert 18 <= window["best_hours"][0] <= 21
