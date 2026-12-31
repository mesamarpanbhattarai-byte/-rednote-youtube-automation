"""Upload a staged preview (cache dir) to YouTube via curl resumable PUT.

Usage: python work/upload_link.py <note_id> <url> <cache_dir>
Preview must exist at <cache_dir>/preview-final.mp4 (yuv420p).
Records keeper + state on success. Public Short, Gaming 15, synthetic ON.
"""
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.credentials import Credentials

from src.keeper import Keeper
from src.queue import State
from src.queue_room import QueueRoom
from src.rewrite import Metadata, ScriptSegment

NOTE_ID, URL, CACHE = sys.argv[1], sys.argv[2], Path(sys.argv[3])

keeper = Keeper("links-keeper.json")
keeper.assert_upload_allowed(URL)

md = Metadata(**json.loads((CACHE / "metadata.json").read_text(encoding="utf-8")))
script = [ScriptSegment(**d) for d in json.loads((CACHE / "script-first30.json").read_text(encoding="utf-8"))]
md.title = md.title.replace("\u2011", "-").replace("\u2019", "'").replace("\u2014", "-")[:100]


# FIX (Dec 31 diagnosis): madeForKids=false ke saath "kids" tags mixed signal dete hain - upload se pehle strip.
md.tags = [t for t in (md.tags or []) if not any(k in t.lower() for k in ("kids", "kid ", "baby", "nursery", "toddler", "children s"))]


def chapters(script):
    total = script[-1].end if script else 0
    targets = list(range(0, int(total) + 1, 30))
    out = []
    for target in targets:
        seg = min(script, key=lambda s: abs(s.start - target))
        mm, ss = int(seg.start // 60), int(seg.start % 60)
        title = " ".join(seg.english_text.split()[:5]).strip(" .,!?—-")
        out.append(f"{mm}:{ss:02d} {title}")
    return "\n".join(out)


hashtags = " ".join("#" + t for t in ("roblox", "inthistown", "robloxstory"))
_hook = script[0].english_text.strip() if script else ""
_fun = f"🔥 {_hook}\n\n" if _hook and _hook not in md.description[:100] else ""
description = f"{_fun}{md.description.strip()}\n\nChapters:\n{chapters(script)}\n\n{hashtags}\n"
if len(description) > 4900:
    description = description[:4900]

_creds_file = sys.argv[6] if len(sys.argv) > 6 else "work/google_creds.json"
creds_d = json.loads(Path(_creds_file).read_text(encoding="utf-8"))
creds = Credentials(
    token=None,
    refresh_token=creds_d["refresh_token_real"],
    client_id=creds_d["client_id"],
    client_secret=creds_d["client_secret"],
    token_uri="https://oauth2.googleapis.com/token",
)
creds.refresh(GoogleRequest())
token = creds.token
print("access_token_obtained:", bool(token), flush=True)

video_path = CACHE / "preview-final.mp4"
import os
if os.environ.get("UPLOAD_FULL_4K") != "1":
    from src.grade import compress_for_upload

    video_path = compress_for_upload(video_path)
size = video_path.stat().st_size
print("file_mb:", round(size / 1e6, 1), "| title:", md.title, flush=True)

# Strict Shorts-only gate: block unless <=179s vertical or ALLOW_LONG=1 (user says "long").
from src.shorts_gate import evaluate, probe_video

_dur, _w, _h = probe_video(video_path)
_CHANNEL = sys.argv[5] if len(sys.argv) > 5 else "main"
_ok, _why = evaluate(_dur, _w, _h, channel=_CHANNEL)
print(f"shorts gate: {_dur:.0f}s {_w}x{_h} -> ok={_ok} ({_why})", flush=True)
if not _ok:
    from src.mistakes import MistakeRegister

    MistakeRegister().record(
        "not_short_format", "Upload blocked: not a Short (user rule: Shorts only until 'long')",
        evidence=f"{_why} | {_w}x{_h} {_dur:.0f}s", video_id=NOTE_ID)
    print("BLOCKED by Shorts gate - not uploading")
    raise SystemExit(3)

# Channel lock: Roblox Shorts only (user strict rule).
from src.channel_lock import evaluate as _channel_lock_ok

_style = sys.argv[4] if len(sys.argv) > 4 else "roblox"
_lok, _lwhy = _channel_lock_ok(_style, _CHANNEL)
print(f"channel lock: style={_style} -> ok={_lok} ({_lwhy})", flush=True)
if not _lok:
    from src.mistakes import MistakeRegister

    MistakeRegister().record("wrong_style_for_channel",
                             "Upload blocked: channel locked to Roblox Shorts only",
                             evidence=_lwhy, video_id=NOTE_ID)
    print("BLOCKED by channel lock - not uploading")
    raise SystemExit(4)

body = json.dumps(
    {
        "snippet": {"title": md.title, "description": description, "tags": md.tags, "categoryId": "15"},
        "status": {"privacyStatus": "public", "madeForKids": False, "containsSyntheticMedia": True},
    }
).encode()
req = urllib.request.Request(
    "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
    data=body, method="POST",
    headers={
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "X-Upload-Content-Type": "video/mp4",
        "X-Upload-Content-Length": str(size),
    },
)
with urllib.request.urlopen(req, timeout=120) as r:
    session_uri = r.headers["Location"]
    print("session_status:", r.status, flush=True)

cmd = [
    "curl.exe", "-s",
    "-X", "PUT",
    "-H", "Content-Type: video/mp4",
    "--retry", "10", "--retry-all-errors", "--retry-delay", "5",
    "-T", str(video_path.resolve()),
    session_uri,
]
r = subprocess.run(cmd, capture_output=True, timeout=3600)
out_text = (r.stdout or b"").decode("utf-8", errors="replace")
err_text = (r.stderr or b"").decode("utf-8", errors="replace")
print("curl_exit:", r.returncode)
print("curl_stdout:", out_text[:600].replace("\n", " "))
print("curl_stderr:", err_text[-300:].replace("\n", " "))
vid = json.loads(out_text)["id"]
print("YOUTUBE_ID:", vid)
print("YOUTUBE_URL: https://www.youtube.com/watch?v=" + vid)
print("PINNED_COMMENT_TO_POST (Studio me paste karo, engagement ke liye):")
print(f"👀 {_hook} — your answer? Drop it below 👇")

keeper.record_everywhere(URL, vid, title=md.title, state_path="state/processed.json", channel=_CHANNEL, style=_style)
st = State(path="state/processed.json")
st.record_success(NOTE_ID, vid)
(CACHE / "uploaded.json").write_text(
    json.dumps({"youtube_id": vid, "title": md.title, "description": description, "tags": md.tags}, ensure_ascii=False, indent=1),
    encoding="utf-8",
)
try:
    QueueRoom(path="state/queue-room.json").move(NOTE_ID, "uploaded")
except Exception as exc:
    print("queue room move skipped:", exc)
print("LOCKED keeper+state+queueroom")

# Post-upload cleanup: permanently delete this video's files (never system files).
try:
    from src.cleanup import cleanup_video

    _clean = cleanup_video(NOTE_ID, cache_dir=CACHE, execute=True)
    print(f"CLEANUP freed {_clean['freed_mb']} MB | targets: {_clean['targets']}")
except Exception as exc:
    print("cleanup skipped:", exc)
