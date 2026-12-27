"""Mistake counter - every mistake is logged, briefed to all AIs, and
blocked from repeating. Strict rule: the same mistake 3 times unresolved
blocks the upload stage until it is fixed and resolved.

Usage:
  python -m src.mistakes list
  python -m src.mistakes add <id> "<title>" "<evidence>"
  python -m src.mistakes resolve <id>
  python -m src.mistakes check     # exit 1 if anything is blocking
"""
import json
import os
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Occurrence:
    ts: str
    evidence: str = ""
    video_id: str = ""


@dataclass
class Mistake:
    id: str
    title: str
    count: int = 0
    resolved: bool = False
    resolve_note: str = ""
    occurrences: list = field(default_factory=list)


# Real incidents from this channel's history - seeded so the counter starts
# with memory instead of zero (counts stay below the block threshold of 3).
SEED = [
    ("wrong_category", "Uploaded as People & Blogs (22) instead of Gaming (15)", 2,
     "L1_W4MP-MO4 cat=22; wFsXyvzRBP8 cat=22"),
    ("title_over_60", "Title over 60 chars - truncated on mobile, keyword buried", 2,
     "Principal title 82+ chars"),
    ("few_tags", "Fewer than 10 tags / almost no long-tail tags", 2,
     "Principal 8 tags; Short 10 tags mostly 2-word"),
    ("thin_description", "Description under ~600 chars, weak for search", 1,
     "Principal desc_len=394"),
    ("weak_hook_first30", "First-30s hook weak - casual scroller leaves in ~5s", 1,
     "Principal original hook scored 40/100"),
    ("yuv444_unplayable", "Render exported yuv444p - preview cannot open in players", 1,
     "preview-final.mp4 yuv444p, user: 'we cant open preview'"),
    ("gemini_key_invalid", "Gemini API key invalid - rewrite stage died", 1,
     "API_KEY_INVALID during 8GK rewrite"),
    ("off_peak_upload", "Uploaded outside winning hours (02/04/10 UTC)", 1,
     "Short published 14:50 UTC"),
    ("duplicate_splits_signals", "Duplicate video split views/signals on launch day", 1,
     "whrseUhYgrE 172 views competing with wFsXyvzRBP8"),
    ("stage_timeout_loss", "600s shell timeout killed long stage, work lost", 2,
     "critics/research stages killed twice at 600s"),
]


class MistakeRegister:
    def __init__(self, path=None, block_threshold: int = 3):
        # MISTAKES_PATH lets tests run hermetically against a temp register.
        self.path = Path(path or os.environ.get("MISTAKES_PATH", "mistakes.json"))
        self.block_threshold = block_threshold
        self._data: dict[str, Mistake] = {}
        self._load()

    def _load(self):
        if self.path.exists():
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            for mid, d in (raw.get("mistakes") or {}).items():
                occ = [Occurrence(**o) for o in d.get("occurrences", [])]
                self._data[mid] = Mistake(
                    id=mid, title=d.get("title", mid), count=int(d.get("count", len(occ))),
                    resolved=bool(d.get("resolved")), resolve_note=d.get("resolve_note", ""),
                    occurrences=occ,
                )

    def save(self):
        payload = {"threshold": self.block_threshold,
                   "mistakes": {mid: {**asdict(m), "occurrences": [asdict(o) for o in m.occurrences]}
                                for mid, m in self._data.items()}}
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        return self.path

    def get(self, mistake_id: str) -> Mistake | None:
        return self._data.get(mistake_id)

    def record(self, mistake_id: str, title: str = "", evidence: str = "", video_id: str = "") -> Mistake:
        m = self._data.get(mistake_id)
        if m is None:
            m = self._data[mistake_id] = Mistake(id=mistake_id, title=title or mistake_id)
        if title and not m.title:
            m.title = title
        m.count += 1
        m.resolved = False
        m.resolve_note = ""
        m.occurrences.append(Occurrence(ts=_now(), evidence=evidence, video_id=video_id))
        self.save()
        print(f"MISTAKE LOGGED [{mistake_id}] x{m.count}: {evidence[:100]}")
        return m

    def resolve(self, mistake_id: str, note: str = "") -> Mistake | None:
        m = self._data.get(mistake_id)
        if m is None:
            return None
        m.resolved = True
        m.resolve_note = note
        self.save()
        return m

    def blocking(self) -> list[Mistake]:
        return [m for m in self._data.values()
                if not m.resolved and m.count >= self.block_threshold]

    def all(self) -> list[Mistake]:
        return sorted(self._data.values(), key=lambda m: (-m.count, m.id))

    def brief(self) -> str:
        items = [m for m in self.all() if not m.resolved]
        if not items:
            return ""
        lines = ["MISTAKE COUNTER - these mistakes already happened; NEVER repeat them:"]
        for m in items:
            last = m.occurrences[-1].evidence if m.occurrences else ""
            lines.append(f"- [{m.id}] x{m.count} - {m.title}" + (f" (last: {last})" if last else ""))
        blocked = [m.id for m in self.blocking()]
        if blocked:
            lines.append(f"BLOCKED (fix + resolve before upload): {', '.join(blocked)}")
        return "\n".join(lines)

    def seed(self) -> None:
        for mid, title, count, evidence in SEED:
            if mid in self._data:
                continue
            m = Mistake(id=mid, title=title, count=0)
            for _ in range(count):
                m.count += 1
                m.occurrences.append(Occurrence(ts=_now(), evidence=evidence))
            self._data[mid] = m
        self.save()


def load_mistake_brief(path=None) -> str:
    try:
        return MistakeRegister(path=path).brief()
    except Exception:
        return ""


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    reg = MistakeRegister()
    if not reg._data:
        reg.seed()
    cmd = argv[0] if argv else "list"
    if cmd == "list":
        for m in reg.all():
            tag = "RESOLVED" if m.resolved else ("BLOCKED" if m.count >= reg.block_threshold else "watch")
            print(f"{tag:9s} x{m.count} [{m.id}] {m.title}")
        return 0
    if cmd == "add" and len(argv) >= 3:
        reg.record(argv[1], argv[2], evidence=argv[3] if len(argv) > 3 else "")
        return 0
    if cmd == "resolve" and len(argv) >= 2:
        m = reg.resolve(argv[1], note=argv[2] if len(argv) > 2 else "")
        print("resolved:", argv[1]) if m else print("not found:", argv[1])
        return 0 if m else 1
    if cmd == "check":
        blocked = reg.blocking()
        for m in blocked:
            print(f"BLOCKED [{m.id}] x{m.count} - {m.title}")
        return 1 if blocked else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
