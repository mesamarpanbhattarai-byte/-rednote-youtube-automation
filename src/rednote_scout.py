"""RedNote trend scout via Apify actor `automation_studio/rednote-trend-forecaster`.

Runs the actor with sector keywords, polls the run, fetches its dataset,
and maps items to queue candidates (same shape as the YouTube autosourcer).
Token comes from env APIFY_TOKEN (or .env) - never hardcode it.
"""
import json
import os
import time
import urllib.request
from pathlib import Path

ACTOR = "automation_studio~rednote-trend-forecaster"
API = "https://api.apify.com/v2"


def _load_token() -> str | None:
    tok = os.environ.get("APIFY_TOKEN")
    if tok:
        return tok
    env = Path(".env")
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("APIFY_TOKEN="):
                return line.split("=", 1)[1].strip()
    return None


def _request(opener, method, url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with opener(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def run_actor(keywords, token, opener=urllib.request.urlopen, poll_s=15, max_polls=40):
    """Start the actor run and poll to completion. Returns dataset items."""
    body = {
        "keywords": list(keywords),
        "maxResults": 10,
        "sortType": "general",
        "noteType": "all",
        "enrichSourcing": True,
        "proxyConfiguration": {"useApifyProxy": True},
        "deduplicateAcrossRuns": False,
        "deduplicationNamespace": "",
    }
    start = _request(opener, "POST", f"{API}/actors/{ACTOR}/runs?token={token}", body=body)
    run = start.get("data") or {}
    run_id = run.get("id")
    if not run_id:
        raise RuntimeError(f"actor run start failed: {str(start)[:200]}")
    status = run.get("status", "")
    polls = 0
    while status not in ("SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT") and polls < max_polls:
        time.sleep(poll_s)
        polls += 1
        info = _request(opener, "GET", f"{API}/actor-runs/{run_id}?token={token}")
        run = info.get("data") or {}
        status = run.get("status", status)
    if status != "SUCCEEDED":
        raise RuntimeError(f"actor run ended {status} after {polls} polls")
    dataset_id = run.get("defaultDatasetId")
    items = _request(opener, "GET", f"{API}/datasets/{dataset_id}/items?token={token}&format=json")
    return items if isinstance(items, list) else []


def items_to_candidates(items) -> list[dict]:
    out = []
    seen = set()
    for it in items or []:
        if not isinstance(it, dict):
            continue
        url = it.get("url") or it.get("link") or it.get("noteUrl") or ""
        note = str(it.get("noteId") or it.get("note_id") or it.get("id") or "")
        if not url and note:
            url = f"https://www.xiaohongshu.com/discovery/item/{note}"
        if not url or url in seen:
            continue
        seen.add(url)
        out.append({
            "video_id": note or url,
            "title": str(it.get("title") or it.get("desc") or "")[:120],
            "url": url,
            "note_id": note,
        })
    return out


def scout(keywords, token=None, opener=urllib.request.urlopen, **kw):
    token = token or _load_token()
    if not token:
        raise RuntimeError("APIFY_TOKEN not set - add APIFY_TOKEN=<your token> to .env (never paste it in chat)")
    items = run_actor(keywords, token, opener=opener, **kw)
    return items_to_candidates(items)


def main(argv=None) -> int:
    import sys

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    keywords = ["roblox", "in this town", "roblox story"]
    if argv:
        keywords = [a for a in argv if not a.startswith("-")]
    try:
        cands = scout(keywords)
    except Exception as exc:
        print(f"rednote scout failed: {exc}")
        return 1
    print(f"rednote scout: {len(cands)} candidates for {keywords}")
    for c in cands[:10]:
        print(f" - {c['note_id']} | {c['title'][:70]} | {c['url'][:80]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
