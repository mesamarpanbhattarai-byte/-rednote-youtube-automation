import json
import os
import shutil
import subprocess
import urllib.request
from pathlib import Path

from .queue import QueueItem, extract_url

DEFAULT_REDNOTE_API_BASE = "https://rednote-api-nzkldq.fly.dev"


class DownloadError(Exception):
    pass


def pick_download_url(data) -> str | None:
    if not isinstance(data, dict) or data.get("status") is not True:
        return None
    for entry in data.get("downloads") or []:
        if isinstance(entry, dict) and entry.get("url"):
            return entry["url"]
        if isinstance(entry, str) and entry:
            return entry
    return None


def download_via_rednote_api(item: QueueItem, out_dir, base_url: str | None = None, opener=None):
    """hostinger-bot/rednote-api (MIT): POST {url} -> downloads[].url. Returns Path or None."""
    base = (base_url or os.environ.get("REDNOTE_API_BASE") or DEFAULT_REDNOTE_API_BASE).rstrip("/")
    opener = opener or urllib.request.urlopen
    url = extract_url(item.raw_line) or item.url
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        req = urllib.request.Request(
            f"{base}/api/rednote",
            data=json.dumps({"url": url}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        if isinstance(data, dict) and data.get("noteId"):
            item.note_id = str(data["noteId"])
        dl_url = pick_download_url(data)
        if not dl_url:
            return None
        suffix = Path(dl_url.split("?")[0]).suffix.lower()
        if suffix not in {".mp4", ".mov", ".mkv", ".webm", ".m4v"}:
            suffix = ".mp4"
        dest = out_dir / f"{item.note_id}{suffix}"
        req2 = urllib.request.Request(dl_url, headers={"User-Agent": "Mozilla/5.0"})
        with opener(req2, timeout=600) as resp:
            dest.write_bytes(resp.read())
        return dest if dest.exists() and dest.stat().st_size > 0 else None
    except Exception:
        return None


def build_command(tool: str, url: str, out_dir, cookies_file=None) -> list[str]:
    out_dir = Path(out_dir)
    if tool == "yt-dlp":
        cmd = ["yt-dlp", "--no-playlist", "-o", str(out_dir / "%(id)s.%(ext)s")]
        if cookies_file:
            cmd += ["--cookies", str(cookies_file)]
        cmd.append(url)
        return cmd
    if tool == "gallery-dl":
        cmd = ["gallery-dl", "-d", str(out_dir)]
        if cookies_file:
            cmd += ["--cookies", str(cookies_file)]
        if shutil.which("gallery-dl") is None and cookies_file:
            pass
        cmd.append(url)
        return cmd
    raise ValueError(f"unknown tool {tool}")


def download_video(item: QueueItem, cookie: str | None, out_dir) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    url = extract_url(item.raw_line) or item.url
    cookies_file = None
    errors = []
    via_api = download_via_rednote_api(item, out_dir)
    if via_api is not None:
        return via_api
    errors.append("rednote-api: no downloadable video")
    try:
        if cookie:
            cookies_file = out_dir / f"cookies-{item.note_id}.txt"
            cookies_file.write_text(cookie, encoding="utf-8")
            try:
                cookies_file.chmod(0o600)
            except OSError:
                pass
        for tool in ("yt-dlp", "gallery-dl"):
            if shutil.which(tool) is None:
                errors.append(f"{tool} not installed")
                continue
            cmd = build_command(tool, url, out_dir, cookies_file=cookies_file)
            try:
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{tool}: {exc}")
                continue
            if result.returncode != 0:
                errors.append(f"{tool} failed: {(result.stderr or result.stdout or '')[-500:]}")
                continue
            candidates = [p for p in out_dir.iterdir() if p.is_file() and p != cookies_file and p.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm", ".m4v"}]
            if candidates:
                return max(candidates, key=lambda p: p.stat().st_size)
            errors.append(f"{tool} produced no video file")
        raise DownloadError("; ".join(errors) or "download failed")
    finally:
        if cookies_file and cookies_file.exists():
            cookies_file.unlink(missing_ok=True)
