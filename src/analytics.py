"""YouTube retention analysis.

Fetches audienceWatchRatio curves (YouTube Analytics API, needs the
yt-analytics.readonly scope), finds the timestamps where viewers drop off,
maps each drop to the script line playing at that moment, and asks an AI
critic why viewers left there and how to fix it in the next video.
"""


def find_dropoffs(rows, min_drop: float = 0.07) -> list[dict]:
    pts = sorted((float(r), float(w)) for r, w in rows)
    out = []
    for (r0, w0), (r1, w1) in zip(pts, pts[1:]):
        drop = w0 - w1
        if drop >= min_drop:
            out.append(
                {
                    "at_ratio": round(r1, 4),
                    "from_ratio": round(w0, 4),
                    "to_ratio": round(w1, 4),
                    "drop": round(drop, 4),
                }
            )
    return out


def _script_at(script, seconds: float) -> str:
    current = ""
    for s in script:
        if s.start <= seconds:
            current = s.english_text
        else:
            break
    return current


def build_retention_prompt(title: str, duration_s: float, script, rows) -> list | str:
    pts = sorted((float(r), float(w)) for r, w in rows)
    drops = find_dropoffs(pts)
    lines = [
        "You are a strict YouTube retention analyst. Data below is real audience retention:",
        f"Video: {title} ({duration_s:.0f}s)",
        f"Retention start {pts[0][1]:.0%} -> end {pts[-1][1]:.0%}" if pts else "No retention data.",
        "",
        "BIGGEST DROP-OFF MOMENTS (timestamp -> script line playing then):",
    ]
    for d in drops:
        sec = d["at_ratio"] * duration_s
        lines.append(
            f"- at {sec:.0f}s ({d['at_ratio']:.0%} through video): retention fell "
            f"{d['from_ratio']:.0%} -> {d['to_ratio']:.0%} (drop {d['drop']:.0%}) "
            f"while script said: \"{_script_at(script, sec)}\""
        )
    if not drops:
        lines.append("- (no drops over 7% between sample points)")
    lines += [
        "",
        "Full script with timestamps:",
        "\n".join(f"[{s.start:.0f}-{s.end:.0f}s] {s.english_text}" for s in script),
        "",
        "Tasks: (1) For each drop-off, explain the most likely reason viewers left at that exact "
        "moment (weak hook, slow pacing, confusing line, missing payoff). (2) Give concrete fixes "
        "to apply to the NEXT video: hook rewrite rules, pattern interrupts, pacing/trimming per "
        "section. Be specific with timestamps and quoted lines. Do not praise generically.",
    ]
    return "\n".join(lines)


def fetch_retention_rows(service, video_id: str, start_date: str, end_date: str) -> list[tuple[float, float]]:
    resp = (
        service.reports()
        .query(
            ids="channel==MINE",
            startDate=start_date,
            endDate=end_date,
            metrics="audienceWatchRatio",
            dimensions="elapsedVideoTimeRatio",
            filters=f"video=={video_id}",
        )
        .execute()
    )
    rows = [(float(r[0]), float(r[1])) for r in resp.get("rows", [])]
    return sorted(rows)


def analyze_retention(service, video_id, title, duration_s, script, providers, start_date, end_date) -> dict:
    rows = fetch_retention_rows(service, video_id, start_date, end_date)
    prompt = build_retention_prompt(title, duration_s, script, rows)
    for p in providers or []:
        call = getattr(p, "call", p)
        try:
            text = call(prompt)
        except Exception:  # noqa: BLE001
            continue
        if text:
            return {"dropoffs": find_dropoffs(rows), "analysis": text, "rows": rows}
    raise RuntimeError("retention analysis failed: no provider succeeded")
