import os
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ArchiveResult:
    ok: bool
    detail: str


MANUAL_DETAIL = (
    "TeraBox automated upload is not reliably available (no official free API); "
    "download the workflow artifact / finished MP4 and upload it to TeraBox manually."
)


def archive_to_terabox(path, cookie: str | None = None) -> ArchiveResult:
    """Best-effort only: never raises, never blocks the YouTube upload."""
    try:
        _ = cookie or os.environ.get("TERABOX_COOKIE")
        if not Path(path).exists():
            return ArchiveResult(ok=False, detail=f"source file missing; {MANUAL_DETAIL}")
        return ArchiveResult(ok=False, detail=MANUAL_DETAIL)
    except Exception as exc:  # noqa: BLE001
        return ArchiveResult(ok=False, detail=f"TeraBox archive failed ({exc}); {MANUAL_DETAIL}")
