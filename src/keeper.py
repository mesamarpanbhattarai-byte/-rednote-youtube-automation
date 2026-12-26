"""Link keeper: one registry of every provided RedNote link and every created
YouTube link, so nothing is ever processed/uploaded twice.

Statuses: provided -> previewed -> verified (blocked) / uploaded (blocked).
A link blocks repeats only once it is verified (user approved its preview)
or uploaded (it already has a YouTube video).
"""
import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from .queue import State, canonical_id

BLOCKING = {"verified", "uploaded", "removed", "private"}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Keeper:
    def __init__(self, path="links-keeper.json"):
        self.path = Path(path)
        self.data: dict = {"links": {}}
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8") or "{}")
                if isinstance(loaded, dict) and isinstance(loaded.get("links"), dict):
                    self.data = loaded
            except json.JSONDecodeError:
                self.data = {"links": {}}

    def _key(self, url_or_note_id: str) -> str:
        return url_or_note_id if "://" not in url_or_note_id else canonical_id(url_or_note_id)

    def _entry(self, url: str, channel: str = "main", style: str = "other") -> dict:
        key = self._key(url)
        e = self.data["links"].setdefault(
            key,
            {
                "source_url": url,
                "note_id": key,
                "channel": channel,
                "style": style,
                "status": "provided",
                "youtube_id": None,
                "youtube_url": None,
                "title": None,
                "created_at": _now(),
                "updated_at": _now(),
            },
        )
        e.setdefault("channel", "main")
        return e

    def get(self, url_or_note_id: str) -> dict | None:
        e = self.data["links"].get(self._key(url_or_note_id))
        if e is not None:
            e.setdefault("channel", "main")
            e.setdefault("style", "other")
        return e

    def is_known(self, url_or_note_id: str) -> bool:
        return self.get(url_or_note_id) is not None

    def is_blocked(self, url_or_note_id: str) -> bool:
        e = self.get(url_or_note_id)
        return bool(e and e.get("status") in BLOCKING)

    def add_provided(self, url: str, channel: str = "main", style: str = "other") -> dict:
        e = self._entry(url, channel=channel, style=style)
        if e.get("style", "other") == "other" and style != "other":
            e["style"] = style
        e["updated_at"] = _now()
        self.save()
        return e

    def mark_previewed(self, url: str, title: str | None = None) -> dict:
        e = self._entry(url)
        if e["status"] not in BLOCKING:
            e["status"] = "previewed"
        if title:
            e["title"] = title
        e["updated_at"] = _now()
        self.save()
        return e

    def mark_verified(self, url: str) -> dict:
        e = self._entry(url)
        e["status"] = "verified"
        e["verified_at"] = _now()
        e["updated_at"] = _now()
        self.save()
        return e

    def mark_removed(self, url: str) -> dict:
        """Video taken down (e.g. development-phase test upload). Keeps history, stays blocked."""
        e = self._entry(url)
        e["status"] = "removed"
        e["removed_at"] = _now()
        e["updated_at"] = _now()
        self.save()
        return e

    def mark_private(self, url: str) -> dict:
        """Made private on YouTube (development-phase): not public, still blocked."""
        e = self._entry(url)
        e["status"] = "private"
        e["privated_at"] = _now()
        e["updated_at"] = _now()
        self.save()
        return e

    def record_upload(self, url: str, youtube_id: str, title: str | None = None, channel: str = "main", style: str | None = None) -> dict:
        e = self._entry(url, channel=channel, style=style or "other")
        if style and e.get("style", "other") == "other":
            e["style"] = style
        e["status"] = "uploaded"
        e["youtube_id"] = youtube_id
        e["youtube_url"] = f"https://www.youtube.com/watch?v={youtube_id}"
        e["uploaded_at"] = _now()
        if title:
            e["title"] = title
        e["updated_at"] = _now()
        self.save()
        return e

    def is_youtube_known(self, youtube_id: str) -> bool:
        return any(e.get("youtube_id") == youtube_id for e in self.data["links"].values())

    def assert_upload_allowed(self, url: str, youtube_id: str | None = None) -> None:
        """Fail closed: raise if this source (or YouTube ID) was already handled."""
        if self.is_blocked(url):
            raise RuntimeError(f"already uploaded/verified/private/removed, refusing repeat: {url}")
        if youtube_id and self.is_youtube_known(youtube_id):
            raise RuntimeError(f"already uploaded (duplicate YouTube ID): {youtube_id}")

    def record_everywhere(self, url: str, youtube_id: str, title: str | None = None, state_path="state/processed.json", channel: str = "main", style: str | None = None) -> dict:
        """Record an upload in BOTH the keeper and the pipeline state list."""
        entry = self.record_upload(url, youtube_id, title=title, channel=channel, style=style)
        State(path=state_path).record_success(entry["note_id"], youtube_id)
        return entry

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Video link keeper")
    p.add_argument("--file", default="links-keeper.json")
    p.add_argument("command", choices=["add", "preview", "verify", "uploaded", "removed", "private", "list", "check"])
    p.add_argument("url", nargs="?", default="")
    p.add_argument("extra", nargs="?", default="", help="youtube_id for uploaded, or title for preview")
    args = p.parse_args(argv)
    k = Keeper(path=args.file)
    if args.command == "list":
        for key, e in sorted(k.data["links"].items()):
            print(f"{e['status']:10} {e.get('source_url')} -> {e.get('youtube_url') or '-'}")
        return 0
    if args.command == "check":
        print("known:", k.is_known(args.url), "blocked:", k.is_blocked(args.url))
        return 0
    if args.command == "add":
        k.add_provided(args.url)
    elif args.command == "preview":
        k.mark_previewed(args.url, title=args.extra or None)
    elif args.command == "verify":
        k.mark_verified(args.url)
    elif args.command == "uploaded":
        k.record_upload(args.url, args.extra)
    elif args.command == "removed":
        k.mark_removed(args.url)
    elif args.command == "private":
        k.mark_private(args.url)
    print("done:", k.get(args.url))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
