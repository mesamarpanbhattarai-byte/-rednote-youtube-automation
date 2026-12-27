"""Always-on background music bed: TEMPOREX - Numbers.

House rule (user, Dec 27): the song is ALWAYS Numbers, the track the user
already provided. It lives at assets/numbers.mp3 (tracked in git so cloud
runs use the same file), loops under the narration at low volume, and the
narration length decides the final duration.
"""
import os
import subprocess
from pathlib import Path

DEFAULT_MUSIC = Path("assets/numbers.mp3")
GAIN = 0.16  # linear volume for the bed under the voice


def find_music(explicit=None) -> Path | None:
    """Numbers only (user strict rule): any candidate whose filename does
    not contain 'numbers' is refused, whatever the env/explicit path says."""
    for cand in (explicit, os.environ.get("NUMBERS_MUSIC"), DEFAULT_MUSIC):
        if cand and Path(cand).exists() and "numbers" in Path(cand).name.lower():
            return Path(cand)
    return None


def _to_wav48(src: Path, out: Path) -> Path:
    """Decode any audio to 48kHz stereo WAV (amix needs identical formats)."""
    if not out.exists() or out.stat().st_mtime < src.stat().st_mtime:
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(src), "-ar", "48000", "-ac", "2",
             "-c:a", "pcm_s16le", str(out)],
            capture_output=True, text=True, check=True, timeout=600,
        )
    return out


def mix_bed(narration, out, music_path=None, gain: float = GAIN) -> Path:
    """Mix narration (full volume) over the looped music bed. Returns out."""
    music = find_music(music_path)
    if music is None:
        raise FileNotFoundError("Numbers music bed not found (assets/numbers.mp3)")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    bed_wav = _to_wav48(music, out.parent / "_numbers-48k.wav")
    voice_wav = _to_wav48(Path(narration), out.parent / "_voice-48k.wav")
    if out.suffix.lower() == ".wav":
        codec_args = ["-c:a", "pcm_s16le", "-ar", "48000"]
    else:  # .mp3 filename but AAC payload needs mp4 container
        codec_args = ["-f", "mp4", "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    cmd = [
        "ffmpeg", "-y",
        "-i", str(voice_wav),
        "-stream_loop", "-1", "-i", str(bed_wav),
        "-filter_complex",
        f"[0:a]volume=1.0[voice];[1:a]volume={gain}[music];[voice][music]amix=inputs=2:duration=first:normalize=0[aout]",
        "-map", "[aout]",
        *codec_args,
        str(out),
    ]
    subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=600)
    return out
