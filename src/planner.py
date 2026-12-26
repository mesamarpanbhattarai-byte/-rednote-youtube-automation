"""Content planner: which style to post next (roblox / girls / funny / other).

Scores every style from real audit data (views, CTR, retention), gives
untried styles an exploration bonus so the channel keeps testing new
content types, then builds a dated plan: style + topic idea + best
upload window per slot. Run: python -m src.planner --out content-plan.md
"""
import argparse
import json
import math
from pathlib import Path

STYLES = ["roblox", "girls", "funny", "other"]

TEMPLATE_TOPICS = {
    "roblox": [
        "POV: I ran my school for one day and made chaos rules",
        "I built a game inside the game and everything broke",
        "24 hours with the worst job in Bloxburg-style city",
        "My avatar got banned for one funny reason",
    ],
    "girls": [
        "Aesthetic cafe morning routine story (animated)",
        "Best-friend surprise gift twist story",
        "Dream bedroom makeover with a secret room",
        "Sisters swap wardrobes for a day - chaos ensues",
    ],
    "funny": [
        "Expectation vs reality: first day at a new school",
        "My cat attended my online class instead of me",
        "Trying viral food hacks until total disaster",
        "World's worst delivery driver in a tiny car",
    ],
    "other": [
        "What if gravity switched off for 60 seconds?",
        "The mystery door under the stairs",
        "If glass could grow like a plant",
        "One minute before the volcano erupts",
    ],
}


def style_stats(videos: list[dict]) -> dict:
    stats = {}
    for style in STYLES:
        vs = [v for v in videos if v.get("style", "other") == style]
        n = len(vs)
        stats[style] = {
            "videos": n,
            "total_views": sum(float(v.get("views", 0) or 0) for v in vs),
            "avg_views": (sum(float(v.get("views", 0) or 0) for v in vs) / n) if n else 0.0,
            "avg_ctr": (sum(float(v.get("ctr", 0) or 0) for v in vs) / n) if n else 0.0,
            "avg_retention_pct": (sum(float(v.get("avg_view_pct", 0) or 0) for v in vs) / n) if n else 0.0,
        }
    return stats


def rank_styles(stats: dict) -> list[dict]:
    ranking = []
    for style, s in stats.items():
        if s["videos"] == 0:
            score = 15.0  # exploration bonus: untried styles get tested
            bonus = 15.0
        else:
            # per-video points: reach (log views) + retention + CTR fit
            per_video = math.log10(s["avg_views"] + 1) * 10 + s["avg_retention_pct"] * 0.5 + s["avg_ctr"] * 2
            score = per_video
            bonus = 0.0
        ranking.append({"style": style, "score": round(score, 1), "exploration_bonus": bonus, **s})
    return sorted(ranking, key=lambda r: -r["score"])


def build_content_plan(videos: list[dict], days: int = 7, brief: str = "") -> str:
    from .channel_audit import best_upload_window

    stats = style_stats(videos)
    ranking = rank_styles(stats)
    window = best_upload_window(videos)
    best_hours = window.get("best_hours") or [18, 19, 20]
    hour = int(best_hours[0])

    # Weighted rotation: #1 style x3, #2 x2, #3/#4 x1 per cycle
    pool = (
        [ranking[0]["style"]] * 3
        + [ranking[1]["style"]] * 2
        + [ranking[2]["style"], ranking[3]["style"]]
    )
    used_topics: dict[str, int] = {s: 0 for s in STYLES}

    lines = [
        "# Content Plan (auto-generated from real channel data)",
        "",
        "## Style scoreboard",
        "",
        "| Style | Videos | Avg views | Avg CTR | Avg retention | Score |",
        "|---|---|---|---|---|---|",
    ]
    for r in ranking:
        lines.append(
            f"| {r['style']} | {r['videos']} | {r['avg_views']:.0f} | {r['avg_ctr']:.1f}% | {r['avg_retention_pct']:.0f}% | {r['score']:.0f} |"
        )
    lines += ["", f"**Best upload window (from your data): around {hour:02d}:00** — {window.get('detail', '')}", ""]
    if brief:
        lines += ["## Audience lessons applied", "", brief.strip(), ""]
    lines += ["## Next slots", ""]
    for slot in range(1, days + 1):
        style = pool[(slot - 1) % len(pool)]
        idx = used_topics[style]
        used_topics[style] += 1
        topic = TEMPLATE_TOPICS[style][idx % len(TEMPLATE_TOPICS[style])]
        lines.append(f"### Slot {slot} — {style} (post ~{hour:02d}:00)")
        lines.append(f"- Topic: {topic}")
        lines.append("- Format: 60s vertical animated story, hook in first 5s, pattern interrupt every 15-20s")
        lines.append("- Queue line: `" + f"[{style}] <rednote-link>" + "`")
        lines.append("")
    return "\n".join(lines)


def main(argv=None) -> int:
    import sys

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    p = argparse.ArgumentParser(description="Content planner (styles that earn views)")
    p.add_argument("--out", default="content-plan.md")
    p.add_argument("--snapshots", default="work/audit-snapshots.jsonl")
    p.add_argument("--keeper", default="links-keeper.json")
    p.add_argument("--days", type=int, default=7)
    args = p.parse_args(argv)

    videos: list[dict] = []
    snap_path = Path(args.snapshots)
    if snap_path.exists():
        lines = [l for l in snap_path.read_text(encoding="utf-8").splitlines() if l.strip()]
        if lines:
            last = json.loads(lines[-1])
            videos = last.get("videos", [])

    # Attribute styles from keeper (youtube_id -> style/channel) when snapshot lacks them
    try:
        from .keeper import Keeper

        k = Keeper(path=args.keeper)
        by_yid = {e.get("youtube_id"): e for e in k.data["links"].values() if e.get("youtube_id")}
        for v in videos:
            e = by_yid.get(v.get("youtube_id"))
            if e:
                v.setdefault("style", e.get("style", "other"))
                v.setdefault("channel", e.get("channel", "main"))
    except Exception:
        pass

    try:
        from .audience import load_brief

        brief = load_brief()
    except Exception:
        brief = ""
    plan = build_content_plan(videos, days=args.days, brief=brief)
    Path(args.out).write_text(plan, encoding="utf-8")
    print(plan)
    print(f"written: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
