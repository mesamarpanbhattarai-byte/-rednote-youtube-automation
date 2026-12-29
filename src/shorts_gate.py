"""Shorts-only gate (user strict rule, Dec 27).

Every upload must be a YouTube Short: duration <= 179s and vertical
(width < height). The only exception is when the user explicitly says
"long" for that video, which sets ALLOW_LONG=1 for that run.
Violations are logged in the mistake counter and block the upload.
"""
import os

MAX_SHORT_S = 179.0


def evaluate(duration_s: float, width: int, height: int, allow_long: bool | None = None, channel: str = "main") -> tuple[bool, str]:
    # ch2 ranking long-form + ch3 faceless mix are exempt from the Shorts gate.
    if (channel or "main") in ("ch2", "ch3"):
        if width and height and width >= height:
            return False, f"{channel} faceless/ranking must still be vertical: {width}x{height}"
        return True, f"{channel} long/mixed format exempt from Shorts gate"
    if allow_long is None:
        allow_long = os.environ.get("ALLOW_LONG", "").lower() in ("1", "true", "yes")
    if allow_long:
        return True, "long allowed by user (ALLOW_LONG=1)"
    if not width or not height or width >= height:
        return False, f"not vertical: {width}x{height} (Shorts must be 9:16 vertical)"
    if duration_s > MAX_SHORT_S:
        return False, f"too long for Shorts: {duration_s:.0f}s > {MAX_SHORT_S:.0f}s (say 'long' to allow, or trim/speed up)"
    return True, "shorts-ok"


def probe_video(path) -> tuple[float, int, int]:
    import subprocess

    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, timeout=120, check=True,
    ).stdout.strip().splitlines()
    # csv rows: stream width,height then format duration (order depends on ffmpeg)
    duration, w, h = 0.0, 0, 0
    for line in out:
        parts = line.split(",")
        if len(parts) == 2 and parts[0].isdigit():
            w, h = int(parts[0]), int(parts[1])
        elif len(parts) == 1:
            try:
                duration = float(parts[0])
            except ValueError:
                pass
    return duration, w, h
