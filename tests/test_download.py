import subprocess
from pathlib import Path

import pytest

import src.download as download
from src.download import DownloadError, build_command, download_via_rednote_api, download_video, pick_download_url


def test_pick_download_url_from_api_response():
    data = {"status": True, "downloads": [{"quality": "HD", "url": "https://cdn.example/v.mp4"}]}
    assert pick_download_url(data) == "https://cdn.example/v.mp4"
    assert pick_download_url({"status": True, "downloads": []}) is None
    assert pick_download_url({"status": False, "error": "bad"}) is None


def test_download_via_rednote_api(tmp_path):
    import io
    import json as _json

    calls = []

    def fake_opener(request, timeout=None):
        url = request.full_url
        calls.append(url)
        if "api/rednote" in url:
            payload = _json.dumps({"status": True, "downloads": [{"quality": "HD", "url": "https://cdn.example/v.mp4"}]}).encode()
            return io.BytesIO(payload)
        return io.BytesIO(b"video-bytes")

    out = download_via_rednote_api(_item(tmp_path), tmp_path, base_url="https://api.example", opener=fake_opener)
    assert out.exists() and out.read_bytes() == b"video-bytes"
    assert len(calls) == 2

from src.queue import QueueItem


def _item(tmp_path):
    return QueueItem(url="https://xhslink.com/aB3fXy", note_id="n1", raw_line="https://xhslink.com/aB3fXy")


def test_build_command_ytdlp_includes_url_and_cookies(tmp_path):
    cmd = build_command("yt-dlp", "https://xhslink.com/aB3fXy", tmp_path, cookies_file=tmp_path / "c.txt")
    assert cmd[0] == "yt-dlp"
    assert "https://xhslink.com/aB3fXy" in cmd
    assert "--cookies" in cmd


def test_build_command_gallery_dl(tmp_path):
    cmd = build_command("gallery-dl", "https://xhslink.com/aB3fXy", tmp_path, cookies_file=None)
    assert cmd[0] == "gallery-dl"
    assert "--cookies" not in cmd


def test_download_video_success_picks_largest_file(tmp_path, monkeypatch):
    def fake_run(cmd, **kw):
        (tmp_path / "small.mp4").write_bytes(b"x")
        (tmp_path / "big.mp4").write_bytes(b"x" * 100)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(download.subprocess, "run", fake_run)
    monkeypatch.setattr(download.shutil, "which", lambda tool: "/usr/bin/" + tool)
    monkeypatch.setattr(download, "download_via_rednote_api", lambda *a, **k: None)
    out = download_video(_item(tmp_path), cookie=None, out_dir=tmp_path)
    assert out == tmp_path / "big.mp4"


def test_download_video_both_fail_raises(tmp_path, monkeypatch):
    def fake_run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, "", "blocked")

    monkeypatch.setattr(download.subprocess, "run", fake_run)
    monkeypatch.setattr(download.shutil, "which", lambda tool: "/usr/bin/" + tool)
    monkeypatch.setattr(download, "download_via_rednote_api", lambda *a, **k: None)
    with pytest.raises(DownloadError):
        download_video(_item(tmp_path), cookie="session=abc", out_dir=tmp_path)
    # cookie temp file must be cleaned up
    assert not list(tmp_path.glob("cookies*.txt"))
