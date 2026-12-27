"""Queue Room Engine - every video link waits in a room, then moves room
to room through the pipeline. Nothing gets lost between stages.

Rooms: inbox -> scripting -> critics -> voice -> grade -> preview_ready
       -> approved -> uploaded   (+ blocked from anywhere, recoverable)

Usage:
  python -m src.queue_room list
  python -m src.queue_room add <url> [priority]
  python -m src.queue_room move <note_id> <room>
  python -m src.queue_room next <room>
"""
import json
import os
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

ROOMS = ["inbox", "scripting", "critics", "voice", "grade",
         "preview_ready", "approved", "uploaded", "blocked"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class RoomItem:
    note_id: str
    url: str
    style: str = "other"
    channel: str = "main"
    priority: int = 0
    room: str = "inbox"
    history: list = field(default_factory=list)


class QueueRoom:
    def __init__(self, path=None):
        # QUEUE_ROOM_PATH lets tests run hermetically.
        self.path = Path(path or os.environ.get("QUEUE_ROOM_PATH", "state/queue-room.json"))
        self._items: dict[str, RoomItem] = {}
        self._load()

    def _load(self):
        if self.path.exists():
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            for nid, d in (raw.get("items") or {}).items():
                self._items[nid] = RoomItem(
                    note_id=nid, url=d.get("url", ""), style=d.get("style", "other"),
                    channel=d.get("channel", "main"), priority=int(d.get("priority", 0)),
                    room=d.get("room", "inbox"), history=list(d.get("history", [])),
                )

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"items": {nid: asdict(i) for nid, i in self._items.items()}}
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        return self.path

    def get(self, note_id: str) -> RoomItem | None:
        return self._items.get(note_id)

    def enqueue(self, url: str, note_id: str, style: str = "other", channel: str = "main", priority: int = 0) -> RoomItem:
        if note_id in self._items:
            return self._items[note_id]
        item = RoomItem(note_id=note_id, url=url, style=style, channel=channel,
                        priority=int(priority), room="inbox",
                        history=[["inbox", _now()]])
        self._items[note_id] = item
        self.save()
        print(f"QUEUED [{note_id}] -> inbox (priority {priority})")
        return item

    def move(self, note_id: str, room: str) -> RoomItem:
        if room not in ROOMS:
            raise ValueError(f"unknown room {room!r}; valid: {ROOMS}")
        item = self._items[note_id]
        item.room = room
        item.history.append([room, _now()])
        self.save()
        print(f"MOVED [{note_id}] -> {room}")
        return item

    def in_room(self, room: str) -> list[RoomItem]:
        return [i for i in self._items.values() if i.room == room]

    def next_up(self, room: str = "inbox") -> RoomItem | None:
        items = self.in_room(room)
        if not items:
            return None
        # highest priority first; ties -> earliest entered (history[0] ts)
        return sorted(items, key=lambda i: (-i.priority, i.history[0][1] if i.history else ""))[0]

    def summary(self) -> str:
        lines = [f"QUEUE ROOM ({len(self._items)} items)"]
        for room in ROOMS:
            items = self.in_room(room)
            if items:
                lines.append(f" {room:14s} x{len(items)}: " + ", ".join(i.note_id[:8] for i in items))
        return "\n".join(lines)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    room = QueueRoom()
    cmd = argv[0] if argv else "list"
    if cmd == "list":
        print(room.summary())
        return 0
    if cmd == "add" and len(argv) >= 2:
        from .queue import canonical_id

        url = argv[1]
        room.enqueue(url, note_id=canonical_id(url), priority=int(argv[2]) if len(argv) > 2 else 0)
        return 0
    if cmd == "move" and len(argv) >= 3:
        room.move(argv[1], argv[2])
        return 0
    if cmd == "next":
        item = room.next_up(argv[1] if len(argv) > 1 else "inbox")
        print(f"{item.note_id} {item.url} priority={item.priority}" if item else "empty")
        return 0 if item else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
