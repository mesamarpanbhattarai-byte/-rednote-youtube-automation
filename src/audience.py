"""Audience feedback loop.

Retention curves from uploaded videos are turned into a short brief
(what viewers loved, where they skipped, concrete fixes). The brief is
saved to audience-brief.md and automatically injected into the rewrite
and research prompts, so every next video is made with that evidence.
"""
from pathlib import Path


def loved_ranges(rows, threshold: float = 0.7) -> list[tuple[float, float]]:
    """Contiguous elapsed-ratio ranges where retention stayed >= threshold."""
    pts = sorted((float(r), float(w)) for r, w in rows)
    ranges: list[tuple[float, float]] = []
    start = None
    prev = None
    for ratio, watch in pts:
        if watch >= threshold:
            if start is None:
                start = ratio
            prev = ratio
        else:
            if start is not None and prev is not None:
                ranges.append((start, prev))
                start = None
                prev = None
    if start is not None and prev is not None:
        ranges.append((start, prev))
    return ranges


def _scale(rows):
    mx = max((w for _, w in rows), default=0)
    return 100.0 if mx > 1.5 else 1.0


def _fmt(sec: float) -> str:
    sec = max(0, int(sec))
    return f"{sec // 60}:{sec % 60:02d}"


def build_brief(retention_by_video: dict, metrics_by_video: dict | None = None) -> str:
    """retention_by_video: {youtube_id: {title, duration_s, rows}}
    metrics_by_video: {youtube_id: {views, impressions, ctr, avg_view_pct, days_since_publish}}"""
    from .analytics import find_dropoffs
    from .channel_audit import diagnose_video

    loved: list[str] = []
    skips: list[str] = []
    fixes: list[str] = []
    metrics_by_video = metrics_by_video or {}
    for vid, info in (retention_by_video or {}).items():
        title = info.get("title", vid)
        duration = float(info.get("duration_s", 0) or 0)
        rows = info.get("rows", [])
        if not rows:
            continue
        scale = _scale(rows)
        threshold = 70.0 if scale > 1.5 else 0.7
        min_drop = 7.0 if scale > 1.5 else 0.07
        for a, b in loved_ranges(rows, threshold=threshold):
            if duration:
                loved.append(f"'{title}': viewers stayed locked in {_fmt(a * duration)}-{_fmt(b * duration)} - keep this beat style (payoff/humor/surprise).")
            else:
                loved.append(f"'{title}': strong retention at {a:.0%}-{b:.0%} through the video.")
        for d in find_dropoffs(rows, min_drop=min_drop):
            sec = d["at_ratio"] * duration if duration else 0
            skips.append(f"'{title}': drop of {d['drop']:.0%} of remaining viewers at {_fmt(sec)} - something here loses people (slow/unclear moment).")
            fixes.append(f"For '{title}'-style videos: add a hook/pattern interrupt BEFORE {_fmt(sec)}; tighten or rework that beat and re-hook curiosity.")
        m = metrics_by_video.get(vid)
        if m:
            diag = diagnose_video(m)
            fixes.append(f"'{title}': {diag['issue']} Fix: {diag['fix']}")
    if not loved:
        loved.append("- No retention data yet (run the channel audit after videos have views).")
    if not skips:
        skips.append("- No big drop-offs detected in available data.")
    if not fixes:
        fixes.append("- Hook in the first 5 seconds; pattern interrupt every 15-20s; honest title payoff.")
    lines = [
        "# Audience Brief (from real viewer data - obey in next videos)",
        "",
        "## Loved by viewers (keep doing this)",
        *loved,
        "",
        "## Where viewers skip — Skipping points (fix these)",
        *skips,
        "",
        "## Fixes for next video",
        *fixes,
        "",
    ]
    return "\n".join(lines)


def load_brief(path="audience-brief.md") -> str:
    p = Path(path)
    if not p.exists():
        return ""
    try:
        return p.read_text(encoding="utf-8").strip()
    except Exception:
        return ""


def save_brief(text: str, path="audience-brief.md") -> Path:
    p = Path(path)
    p.write_text(text, encoding="utf-8")
    return p
