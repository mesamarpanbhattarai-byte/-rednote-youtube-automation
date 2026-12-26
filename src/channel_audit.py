"""Channel audit: why views get stuck, when to upload, what to fix next.

Pure diagnosis rules encode standard YouTube signals (impressions -> CTR ->
retention -> satisfaction). An AI panel (any configured providers) then
turns the numbers into specific fixes for the next videos. Live data needs
the yt-analytics.readonly scope; see work/channel_audit_run.py.
"""
import statistics


def diagnose_video(m: dict) -> dict:
    views = float(m.get("views", 0) or 0)
    impressions = float(m.get("impressions", 0) or 0)
    ctr = float(m.get("ctr", 0) or 0)
    avd = float(m.get("avg_view_pct", 0) or 0)
    days = float(m.get("days_since_publish", 0) or 0)
    if impressions >= 1000 and ctr < 2.0:
        return {
            "status": "issue",
            "issue": f"Low title/thumbnail CTR ({ctr:.1f}%): YouTube served the video {int(impressions)} times but viewers pass - title/thumbnail not earning the click.",
            "fix": "Rewrite title front-loaded with the payoff keyword; thumbnail with 3-4 word text, high contrast, one clear facial/object focus. Re-test CTR after change.",
        }
    if avd and avd < 35:
        return {
            "status": "issue",
            "issue": f"Retention problem: average viewer watches only {avd:.0f}% - viewers drop early (weak hook or slow middle).",
            "fix": "Hook in first 5s (show the payoff/tease), pattern interrupt every 15-20s, cut dead sections, end with a loop/CTA. Check dropoff timestamps in retention curve.",
        }
    if views < 100 and days >= 7 and impressions < 500:
        return {
            "status": "issue",
            "issue": "Not being pushed: impressions near zero after a week - relevance/session signals are weak (topic mismatch for the channel/watch history, or initial test audience did not click/stay).",
            "fix": "Tighten niche and keywords (title/tags/description match search terms), publish when your audience is online, first-hour CTR+retention seeds the next test round. Consider a stronger hook rework and re-upload as a new video (never duplicate the same file).",
        }
    if views >= 100:
        return {"status": "healthy", "issue": "Metrics look healthy (clicks and retention earning distribution).", "fix": "Keep the same title structure/hook style; study the retention curve peaks and repeat what held viewers."}
    return {"status": "unknown", "issue": "Not enough data yet (too new or too few impressions).", "fix": "Wait for impressions, then re-check CTR first, retention second."}


def best_upload_window(videos: list[dict]) -> dict:
    by_hour: dict[int, float] = {}
    for v in videos:
        try:
            h = int(v.get("publish_hour"))
        except (TypeError, ValueError):
            continue
        by_hour[h] = by_hour.get(h, 0.0) + float(v.get("views", 0) or 0)
    if not by_hour:
        return {"best_hours": [], "detail": "no videos with publish times"}
    ranked = sorted(by_hour.items(), key=lambda kv: -kv[1])
    best = [h for h, _ in ranked[:3]]
    top_views = ranked[0][1]
    return {
        "best_hours": best,
        "detail": f"hour {best[0]}:00 leads with {int(top_views)} total views in sample; publish test uploads in the top window and compare CTR/AVD vs other slots",
    }


def build_audit_report(videos: list[dict], retired=None) -> dict:
    rows = []
    for v in videos:
        d = diagnose_video(v)
        rows.append({"title": v.get("title", ""), "style": v.get("style", "other"), "channel": v.get("channel", "main"), "views": v.get("views", 0), "status": d["status"], "issue": d["issue"], "fix": d["fix"]})
    return {
        "videos": rows,
        "best_upload_window": best_upload_window(videos),
        "summary": {
            "total_videos": len(rows),
            "healthy": sum(1 for r in rows if r["status"] == "healthy"),
            "issues": sum(1 for r in rows if r["status"] == "issue"),
        },
    }
