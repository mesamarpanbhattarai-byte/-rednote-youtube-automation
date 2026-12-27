import subprocess

from src.video_critic import analyze_video, fix_loudness


def _clip(path, dur=2):
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c=red:s=720x1280:d={dur}:r=30",
         "-f", "lavfi", "-i", f"sine=frequency=440:duration={dur}",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)],
        capture_output=True, check=True, timeout=180,
    )
    return path


def test_analyze_flags_not_4k_and_sync(tmp_path):
    p = _clip(tmp_path / "v.mp4")
    from src.rewrite import ScriptSegment

    script = [ScriptSegment(0, 9.0, "much longer than the clip")]
    r = analyze_video(p, script)
    codes = {i["code"] for i in r["issues"]}
    assert "NOT_4K" in codes
    assert "SYNC_DRIFT" in codes
    assert r["lufs"] is not None


def test_fix_loudness_copies_video(tmp_path):
    p = _clip(tmp_path / "v.mp4")
    out = fix_loudness(p, tmp_path / "fixed.mp4")
    assert out.exists() and out.stat().st_size > 0
