import subprocess

import pytest

from src.music import SOURCE_GAIN, find_music, is_silent, mix_bed, mix_original, muted_copy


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


def _src_video(path):
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=green:s=360x640:d=3:r=30",
         "-f", "lavfi", "-i", "sine=frequency=220:duration=3",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)],
        capture_output=True, check=True, timeout=180,
    )
    return path


def test_mix_original_mutes_source_strict(tmp_path):
    # STRICT SOURCE MUTE (Dec 30): source audio must never be decoded/mixed.
    assert SOURCE_GAIN == 0.0
    src = _src_video(tmp_path / "src.mp4")
    voice = _tone(tmp_path / "voice.wav", 2)
    out = mix_original(voice, src, tmp_path / "mixed-final.wav")
    assert out.exists() and out.stat().st_size > 0
    # source was never even decoded to a wav cache
    assert not (tmp_path / "_source-48k.wav").exists()
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)],
        capture_output=True, text=True, timeout=60,
    )
    assert 1.5 < float(probe.stdout.strip()) < 3.0  # follows narration, not source


def test_mix_original_rejects_nonzero_gain(tmp_path):
    src = _src_video(tmp_path / "src.mp4")
    voice = _tone(tmp_path / "voice.wav", 1)
    with pytest.raises(ValueError):
        mix_original(voice, src, tmp_path / "x.wav", gain=0.2)


def test_muted_copy_is_silent(tmp_path):
    src = _src_video(tmp_path / "src.mp4")
    assert not is_silent(src)
    muted = muted_copy(src)
    assert muted.exists() and muted.name == "src.muted.mp4"
    assert is_silent(muted)
