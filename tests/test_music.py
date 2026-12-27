import subprocess

from src.music import find_music, mix_bed


def _tone(path, seconds=2):
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
         "-c:a", "pcm_s16le", str(path)],
        capture_output=True, check=True, timeout=120,
    )
    return path


def test_music_rejects_non_numbers(tmp_path):
    other = tmp_path / "some-song.mp3"
    other.write_bytes(b"x")
    assert find_music(explicit=other) is not None  # falls through to assets default
    assert find_music(explicit=other).name == "numbers.mp3"

    music = find_music()
    assert music is not None
    assert music.name == "numbers.mp3"


def test_mix_bed_duration_follows_narration(tmp_path):
    voice = _tone(tmp_path / "voice.wav", 2)
    out = mix_bed(voice, tmp_path / "mixed.mp3")
    assert out.exists() and out.stat().st_size > 0
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)],
        capture_output=True, text=True, timeout=60,
    )
    assert 1.5 < float(probe.stdout.strip()) < 3.0
