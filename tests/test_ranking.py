import subprocess

from src.ranking import RankClip, best_window, plan_ranking, render_ranking


def test_plan_ranks_best_last_with_sfx():
    clips = [
        RankClip("a.mp4", score=10),
        RankClip("b.mp4", score=900),
        RankClip("c.mp4", score=300),
    ]
    plan = plan_ranking(clips)
    assert [p["rank"] for p in plan] == [3, 2, 1]  # countdown order, #1 last in file order? best last
    assert plan[-1]["path"] == "b.mp4" and plan[-1]["sfx"] == "vine_boom"
    assert plan[-2]["sfx"] == "record_scratch"


def test_best_window_picks_motion_peak():
    scores = [0, 0, 1, 1, 9, 9, 9, 1, 0, 0, 0, 0]
    assert best_window(scores, window_s=3, exclude_first_s=1) == 4


def _clip(path, color, dur=4):
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c={color}:s=360x640:d={dur}:r=30",
         "-f", "lavfi", "-i", f"sine=frequency=440:duration={dur}",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)],
        capture_output=True, check=True, timeout=180,
    )
    return path


def test_render_ranking_two_clips(tmp_path):
    a = _clip(tmp_path / "a.mp4", "red")
    b = _clip(tmp_path / "b.mp4", "blue")
    sfx_dir = tmp_path / "sfx"
    sfx_dir.mkdir()
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=880:duration=1",
         "-c:a", "pcm_s16le", str(sfx_dir / "vine_boom.wav")],
        capture_output=True, check=True, timeout=120,
    )
    out = render_ranking(
        [RankClip(str(a), score=1, start=0, duration=2),
         RankClip(str(b), score=9, start=1, duration=2)],
        tmp_path / "ranked.mp4", sfx_dir=str(sfx_dir), numbers=False,
    )
    assert out.exists() and out.stat().st_size > 0
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)],
        capture_output=True, text=True, timeout=60,
    )
    assert 3.0 < float(probe.stdout.strip()) < 5.0
