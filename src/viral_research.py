"""Viral research agent.

Analyzes currently-viral videos in the channel's sector (normalized metrics
from the YouTube Data API) to find WHY they spread - view velocity, duration
sweet spot, title-word patterns, engagement rate, publish hours - then
writes viral-patterns.md, which the research-metadata prompt must apply
to our next videos (titles, descriptions, tags, hashtags, upload timing).
"""
import json
import math
import re
import statistics
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


def _parse_duration_s(iso: str) -> float:
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0.0
    h, mi, s = (int(x) if x else 0 for x in m.groups())
    return h * 3600 + mi * 60 + s


def analyze_viral_videos(items: list[dict]) -> dict:
    items = list(items or [])
    if not items:
        return {"count": 0, "median_duration_s": 0, "avg_daily_views": 0.0, "top_title_words": [], "best_publish_hours": [], "avg_engagement_rate": 0.0}
    durations = [float(v.get("duration_s", 0) or 0) for v in items]
    daily = []
    engagements = []
    words: Counter = Counter()
    hours: dict[int, float] = {}
    for v in items:
        views = float(v.get("viewCount", v.get("views", 0)) or 0)
        days = max(1.0, float(v.get("published_days_ago", 1) or 1))
        daily.append(views / days)
        likes = float(v.get("likeCount", 0) or 0)
        if views > 0:
            engagements.append(likes / views)
        for w in re.findall(r"[A-Za-z]{4,}", v.get("title", "")):
            words[w.lower()] += 1
        if v.get("publish_hour") is not None:
            h = int(v["publish_hour"])
            hours[h] = hours.get(h, 0.0) + views
    best_hours = [h for h, _ in sorted(hours.items(), key=lambda kv: -kv[1])[:3]]
    return {
        "count": len(items),
        "median_duration_s": round(statistics.median(durations), 1) if durations else 0,
        "avg_daily_views": round(statistics.mean(daily), 1) if daily else 0.0,
        "top_title_words": [[w, c] for w, c in words.most_common(8)],
        "best_publish_hours": best_hours,
        "avg_engagement_rate": round(statistics.mean(engagements), 4) if engagements else 0.0,
    }


def build_viral_brief(patterns: dict) -> str:
    if not patterns.get("count"):
        return "# Viral Patterns\n\n- No viral reference videos analyzed yet. Add links via work/viral_research_run.py.\n"
    words = ", ".join(w for w, _ in patterns.get("top_title_words", [])[:6]) or "(none)"
    hours = patterns.get("best_publish_hours") or []
    lines = [
        "# Viral Patterns (from real viral videos in our sector - apply these)",
        "",
        f"- Sample: {patterns.get('count', 0)} viral videos, averaging {patterns.get('avg_daily_views', 0):,.0f} views/day each.",
        f"- Duration sweet spot: ~{patterns.get('median_duration_s', 0):.0f}s median - keep our videos near this length.",
        f"- Title words that repeat across winners: {words}.",
        f"- Average like/view engagement: {patterns.get('avg_engagement_rate', 0):.1%}.",
    ]
    if hours:
        lines.append(f"- Winning publish hours (UTC): {', '.join(f'{h:02d}:00' for h in hours)} - prefer these slots.")
    lines += [
        "",
        "Apply: front-load winning title words honestly, match the sweet-spot duration,",
        "mirror the hook structure of the winners, and upload in the winning hours.",
        "",
    ]
    return "\n".join(lines)


def load_viral_patterns(path="viral-patterns.md") -> str:
    p = Path(path)
    if not p.exists():
        return ""
    try:
        return p.read_text(encoding="utf-8").strip()
    except Exception:
        return ""


def save_viral_patterns(patterns: dict, path="viral-patterns.md") -> Path:
    p = Path(path)
    p.write_text(build_viral_brief(patterns), encoding="utf-8")
    return p


def fetch_video_items(service, video_ids: list[str]) -> list[dict]:
    """Normalize YouTube Data API video items into analyze_viral_videos shape."""
    if not video_ids:
        return []
    resp = service.videos().list(part="snippet,statistics,contentDetails", id=",".join(video_ids)).execute()
    now = datetime.now(timezone.utc)
    out = []
    for it in resp.get("items", []):
        snip = it.get("snippet") or {}
        stats = it.get("statistics") or {}
        published = snip.get("publishedAt", "")
        days = 1
        hour = 0
        try:
            pub = datetime.fromisoformat(published.replace("Z", "+00:00"))
            days = max(1, (now - pub).days)
            hour = pub.hour
        except Exception:
            pass
        out.append(
            {
                "id": it.get("id"),
                "title": snip.get("title", ""),
                "tags": snip.get("tags", []),
                "viewCount": int(stats.get("viewCount", 0) or 0),
                "likeCount": int(stats.get("likeCount", 0) or 0),
                "duration_s": _parse_duration_s((it.get("contentDetails") or {}).get("duration", "")),
                "published_days_ago": days,
                "publish_hour": hour,
            }
        )
    return out
