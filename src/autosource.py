"""Auto-sourcer: find trending source videos without pasting links.

RedNote's API has no search endpoint (it only resolves a given URL), so the
scout searches YouTube for sector story Shorts ("in this town" roblox etc.),
keeps only viable Shorts (25-179s), drops anything the keeper/queue room
already knows, and enqueues the rest. The cloud pipeline (every 6h) then
builds + uploads them under the standing no-ask rule.

Usage:
  python -m src.autosource [--limit 3] [--queries "in this town roblox,roblox story"]
"""
import argparse
import json
import sys
from pathlib import Path

DEFAULT_QUERIES = ["in this town roblox", "roblox story shorts", "roblox funny story"]


def _duration_s(iso: str) -> float:
    import re

    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0.0
    h, mi, s = (int(x) if x else 0 for x in m.groups())
    return h * 3600 + mi * 60 + s


def search_candidates(service, queries=DEFAULT_QUERIES, max_per_query=10) -> list[dict]:
    """Raw candidates from YouTube search (most-viewed first per query)."""
    out = []
    seen = set()
    for q in queries:
        resp = service.search().list(
            part="snippet", q=q, type="video", videoDuration="short",
            order="viewCount", maxResults=max_per_query,
        ).execute()
        for it in resp.get("items", []):
            vid = (it.get("id") or {}).get("videoId")
            if not vid or vid in seen:
                continue
            seen.add(vid)
            out.append({
                "video_id": vid,
                "title": (it.get("snippet") or {}).get("title", ""),
                "url": f"https://www.youtube.com/watch?v={vid}",
                "note_id": f"yt_{vid}",
            })
    return out


def filter_candidates(service, candidates, keeper=None, room=None) -> list[dict]:
    """Keep viable Shorts (25-179s) the keeper/queue room have never seen."""
    if not candidates:
        return []
    ids = ",".join(c["video_id"] for c in candidates)
    resp = service.videos().list(part="contentDetails", id=ids).execute()
    durations = {}
    for it in resp.get("items", []):
        durations[it["id"]] = _duration_s((it.get("contentDetails") or {}).get("duration", ""))
    kept = []
    for c in candidates:
        d = durations.get(c["video_id"], 0)
        if not (25 <= d <= 179):
            continue
        c["duration_s"] = d
        if keeper is not None and (keeper.is_known(c["note_id"]) or keeper.is_known(c["url"])):
            continue
        if room is not None and room.get(c["note_id"]) is not None:
            continue
        kept.append(c)
    return kept


def enqueue_candidates(candidates, keeper, room, queue_txt="queue.txt", style="roblox") -> list[dict]:
    # RedNote-only rule (user): YouTube sources are refused unless the user
    # explicitly allows them (ALLOW_YOUTUBE_SOURCE=1 for that run).
    import os as _os

    if _os.environ.get("ALLOW_YOUTUBE_SOURCE", "").lower() not in ("1", "true", "yes"):
        candidates = [c for c in candidates if "youtube.com/watch" not in c.get("url", "")]
    queued = []
    qpath = Path(queue_txt)
    existing = qpath.read_text(encoding="utf-8") if qpath.exists() else ""
    from .classifier import classify

    routed = []
    for c in candidates:
        verdict = classify(c.get("title", "") + " " + c.get("url", ""))
        if verdict["channel"] is None:
            print(f"UNROUTED [{c.get('note_id')}] {verdict['reason']} - skipped (needs user decision)")
            continue
        c = {**c, "channel": verdict["channel"], "style": verdict["style"]}
        routed.append(c)
    candidates = routed
    with open(qpath, "a", encoding="utf-8") as fh:
        for i, c in enumerate(candidates):
            cstyle = c.get("style", style)
            cchan = c.get("channel", "main")
            if not keeper.is_known(c["url"]):
                keeper.add_provided(c["url"], channel=cchan, style=cstyle)
            room.enqueue(c["url"], note_id=c["note_id"], style=cstyle, channel=cchan, priority=10 - i)
            if c["url"] not in existing:
                prefix = f"[{cstyle}] ch2: " if cchan == "ch2" else f"[{cstyle}] "
                fh.write(f"{prefix}{c['url']}\n")
                existing += c["url"]
            queued.append(c)
    return queued


def _service_from_creds_file(path="work/google_creds_analytics.json"):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    p = Path(path)
    if p.exists():
        d = json.loads(p.read_text(encoding="utf-8"))
        creds = Credentials(token=None, refresh_token=d["refresh_token_real"], client_id=d["client_id"],
                            client_secret=d["client_secret"], token_uri="https://oauth2.googleapis.com/token")
    else:  # cloud: env creds via Settings
        import os

        creds = Credentials(token=None, refresh_token=os.environ["GOOGLE_REFRESH_TOKEN"],
                            client_id=os.environ["GOOGLE_CLIENT_ID"], client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
                            token_uri="https://oauth2.googleapis.com/token")
    return build("youtube", "v3", credentials=creds)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Auto-source trending Shorts into the queue")
    ap.add_argument("--limit", type=int, default=3)
    ap.add_argument("--queries", default=",".join(DEFAULT_QUERIES))
    ap.add_argument("--rednote", action="store_true", help="scout RedNote trends via Apify instead of YouTube search")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    from .keeper import Keeper
    from .queue_room import QueueRoom

    keeper = Keeper("links-keeper.json")
    room = QueueRoom(path="state/queue-room.json")
    if args.rednote:
        from .rednote_scout import scout

        keywords = [q.strip() for q in args.queries.split(",") if q.strip()]
        try:
            candidates = scout(keywords)
        except Exception as exc:
            print(f"rednote scout failed: {exc}")
            return 1
        fresh = [c for c in candidates
                 if not keeper.is_known(c["url"]) and room.get(c["note_id"]) is None][: args.limit]
        queued = enqueue_candidates(fresh, keeper, room)
        print(f"rednote autosource: {len(candidates)} found, {len(queued)} queued")
        for c in queued:
            print(f" QUEUED [{c['note_id']}] | {c['title'][:70]}")
            print(f"   {c['url']}")
        print(room.summary())
        return 0
    service = _service_from_creds_file()
    candidates = search_candidates(service, queries=[q.strip() for q in args.queries.split(",") if q.strip()])
    keeper = Keeper("links-keeper.json")
    room = QueueRoom(path="state/queue-room.json")
    fresh = filter_candidates(service, candidates, keeper=keeper, room=room)[: args.limit]
    queued = enqueue_candidates(fresh, keeper, room)
    print(f"autosource: {len(candidates)} found, {len(queued)} queued")
    for c in queued:
        print(f" QUEUED [{c['note_id']}] {c.get('duration_s', 0):.0f}s | {c['title'][:70]}")
        print(f"   {c['url']}")
    print(room.summary())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
