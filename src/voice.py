import json
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass
class FitDecision:
    atempo_factor: float
    pad_seconds: float
    trim_seconds: float


def fit_plan(segments, durations: list[float]) -> list[FitDecision]:
    """Pad short narration; speed up (max 1.15x) then trim over-long narration."""
    out = []
    for seg, dur in zip(segments, durations):
        target = max(0.1, float(seg.end) - float(seg.start))
        if dur <= target:
            out.append(FitDecision(atempo_factor=1.0, pad_seconds=target - dur, trim_seconds=0.0))
        else:
            factor = min(1.15, dur / target)
            adjusted = dur / factor
            out.append(FitDecision(atempo_factor=factor, pad_seconds=0.0, trim_seconds=max(0.0, adjusted - target)))
    return out


def timeline_gaps(script) -> list[float]:
    """Silence before each segment: leading offset for the first, inter-segment gaps after."""
    gaps = []
    prev_end = 0.0
    for seg in script:
        gaps.append(max(0.0, float(seg.start) - prev_end))
        prev_end = float(seg.end)
    return gaps


def _probe_duration(path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(path)],
        capture_output=True, text=True, check=True, timeout=120,
    )
    return float(json.loads(result.stdout)["format"]["duration"])


def synthesize(script, voice_name: str, out_dir) -> Path:
    import asyncio

    import edge_tts

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    async def _save(text, dest):
        await edge_tts.Communicate(text, voice_name).save(str(dest))

    raw_files = []
    for i, seg in enumerate(script):
        dest = out_dir / f"seg-{i:03d}.mp3"
        asyncio.run(_save(seg.english_text, dest))
        raw_files.append(dest)

    durations = [_probe_duration(p) for p in raw_files]
    plan = fit_plan(script, durations)
    fitted = []
    concat_inputs = []
    for i, (seg, raw, decision) in enumerate(zip(script, raw_files, plan)):
        fitted_path = out_dir / f"fit-{i:03d}.wav"
        target = max(0.1, float(seg.end) - float(seg.start))
        filters = []
        if decision.atempo_factor != 1.0:
            filters.append(f"atempo={decision.atempo_factor:.4f}")
        filters.append(f"apad=whole_dur={target}")
        filters.append(f"atrim=end={target}")
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(raw), "-af", ",".join(filters), "-ar", "48000", str(fitted_path)],
            capture_output=True, text=True, check=True, timeout=300,
        )
        fitted.append(fitted_path)
        concat_inputs.append(fitted_path)

    # Position narration on the real timeline: silence for the leading offset and gaps.
    sequence: list[Path] = []
    for i, (gap, fitted_path) in enumerate(zip(timeline_gaps(script), concat_inputs)):
        if gap > 0.01:
            silence = out_dir / f"silence-{i:03d}.wav"
            subprocess.run(
                ["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=cl=stereo:r=48000", "-t", str(gap), str(silence)],
                capture_output=True, text=True, check=True, timeout=120,
            )
            sequence.append(silence)
        sequence.append(fitted_path)

    list_file = out_dir / "concat.txt"
    list_file.write_text("".join(f"file '{p.resolve()}'\n" for p in sequence), encoding="utf-8")
    joined = out_dir / "voice-joined.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(list_file), str(joined)],
        capture_output=True, text=True, check=True, timeout=300,
    )
    final = out_dir / "voiceover.mp3"
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(joined), "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-codec:a", "libmp3lame", "-q:a", "2", str(final)],
        capture_output=True, text=True, check=True, timeout=300,
    )
    return final
