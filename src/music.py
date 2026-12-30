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

# STRICT SOURCE MUTE (user rule, Dec 30 - supersedes "keep original sound"):
# a freshly downloaded RedNote video's own audio (its BGM/dialogue) must
# NEVER reach the final mix - two different sounds playing at once was the
# complaint. Final audio = narration + Numbers bed ONLY.
SOURCE_GAIN = 0.0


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


def muted_copy(video, out=None) -> Path:
    """Stream-copy video into a new file whose audio track is pure silence.

    Belt-and-suspenders ingest step: even if some later stage mistakenly
    maps the source audio, a muted copy carries nothing to leak. Video is
    copied (no re-encode), so this is fast.
    """
    video = Path(video)
    out = Path(out) if out else video.with_name(video.stem + ".muted" + video.suffix)
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(video),
         "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
         "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "64k",
         "-shortest", str(out)],
        capture_output=True, text=True, check=True, timeout=600,
    )
    return out


def is_silent(path) -> bool:
    """True when the (first) audio track measures as silence (< -60 dB mean)."""
    import re as _re

    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True, text=True, timeout=300,
    )
    m = _re.search(r"mean_volume:\s*([-\d.]+) dB", r.stderr or "")
    if not m:
        return "-inf" in (r.stderr or "")  # no audio samples at all == silent
    return float(m.group(1)) < -60.0


def mix_original(narration, source_video, out, gain: float | None = None) -> Path:
    """Final-audio pass. STRICT: the RedNote source audio is never decoded
    or mixed in (gain forced to 0.0; asking for gain>0 is an error).

    `source_video` is accepted for signature compatibility with existing
    callers but deliberately unused for audio - that is the guarantee.
    Output = narration (already carrying the Numbers bed) converted to
    48 kHz stereo WAV, duration following the narration.
    """
    if gain is not None and float(gain) != 0.0:
        raise ValueError(
            f"strict source-mute rule: source gain must be 0.0, got {gain!r} "
            "(RedNote BGM must never play alongside narration/Numbers)")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    stale = out.parent / "_source-48k.wav"
    if stale.exists():
        stale.unlink()  # never let a pre-rule cached source decode survive
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(narration), "-ar", "48000", "-ac", "2",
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
