import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

URL_RE = re.compile(r"https?://[^\s\"'<>]+")
NOTE_ID_RE = re.compile(r"/(?:explore|discovery/item)/([A-Za-z0-9]+)")


def extract_url(line: str) -> str | None:
    m = URL_RE.search(line or "")
    if not m:
        return None
    return m.group(0).rstrip(".,)\"'")


def canonical_id(url: str) -> str:
    m = NOTE_ID_RE.search(url)
    if m:
        return m.group(1)
    if "youtube.com/watch" in url or "youtu.be/" in url:
        import re as _re

        vm = _re.search(r"[?&]v=([\w-]{11})", url) or _re.search(r"youtu\.be/([\w-]{11})", url)
        if vm:
            return f"yt_{vm.group(1)}"
    if "xhslink.com" in url:
        clean = url.split("?")[0].split("#")[0].rstrip("/")
        return hashlib.sha1(clean.encode()).hexdigest()[:16]
    path = url.split("?")[0].rstrip("/")
    tail = path.rsplit("/", 1)[-1]
    return tail or hashlib.sha1(url.encode()).hexdigest()[:16]


@dataclass
class QueueItem:
    url: str
    note_id: str
    raw_line: str
    channel: str = "main"
    style: str = "other"


def load_queue(path) -> list[QueueItem]:
    items: list[QueueItem] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        # Optional routing prefixes (either order):
        #   channel: "ch2: <url>" (default main)
        #   style:   "[roblox] <url>" / "[girls]" / "[funny]" (default other)
        channel = "main"
        style = "other"
        changed = True
        while changed:
            changed = False
            m = re.match(r"^\[([A-Za-z0-9_-]+)\]\s+(.+)$", stripped)
            if m:
                style = m.group(1).lower()
                stripped = m.group(2).strip()
                changed = True
                continue
            m = re.match(r"^(ch\d+[a-z]*):\s+(.+)$", stripped)
            if m:
                channel = m.group(1).lower()
                stripped = m.group(2).strip()
                changed = True
        url = extract_url(stripped)
        if url is None:
            continue
        items.append(QueueItem(url=url, note_id=canonical_id(url), raw_line=line, channel=channel, style=style))
    return items


class State:
    def __init__(self, path):
        self.path = Path(path)
        self.data: dict = {}
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8") or "{}")
            except json.JSONDecodeError:
                self.data = {}

    def _entry(self, note_id: str) -> dict:
        return self.data.setdefault(note_id, {"attempts": 0, "status": "pending", "reason": None, "youtube_id": None})

    def is_done(self, note_id: str) -> bool:
        e = self.data.get(note_id)
        if not e:
            return False
        return e.get("status") == "done" or e.get("attempts", 0) >= 3

    def should_retry(self, note_id: str) -> bool:
        e = self.data.get(note_id)
        if not e or e.get("status") == "done":
            return False
        return e.get("attempts", 0) < 3

    def record_failure(self, note_id: str, reason: str) -> None:
        e = self._entry(note_id)
        e["attempts"] = e.get("attempts", 0) + 1
        e["status"] = "failed"
        e["reason"] = reason
        self.save()

    def record_success(self, note_id: str, youtube_id: str) -> None:
        e = self._entry(note_id)
        e["status"] = "done"
        e["youtube_id"] = youtube_id
        e["reason"] = None
        self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)
