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
            # Speed up (up to 1.35x) instead of cutting speech; any remaining
            # overflow is kept whole by build_segment_filter (never mid-word cuts).
            factor = min(1.35, dur / target)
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


def build_segment_filter(decision, target: float, pitch: float = 1.0) -> str:
    filters = []
    if pitch and pitch != 1.0:
        filters.append(f"rubberband=pitch={pitch}")
    if decision.atempo_factor != 1.0:
        filters.append(f"atempo={decision.atempo_factor:.4f}")
    if decision.trim_seconds and decision.trim_seconds > 0:
        # Speech still overruns its window: keep it whole (sentence endings are
        # never cut). The concat step absorbs the overflow from following gaps.
        return ",".join(filters)
    filters.append(f"apad=whole_dur={target}")
    filters.append(f"atrim=end={target}")
    return ",".join(filters)


def _has_rubberband() -> bool:
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True, timeout=60)
        return "rubberband" in (r.stdout + r.stderr)
    except Exception:
        return False


def _fetch_elevenlabs_mp3(text: str, api_key: str, voice_id: str, model_id: str, opener=None) -> bytes:
    import urllib.request
    import json as _json

    body = _json.dumps(
        {
            "text": text,
            "model_id": model_id,
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
        }
    ).encode()
    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
        data=body,
        method="POST",
        headers={"xi-api-key": api_key, "Content-Type": "application/json", "Accept": "audio/mpeg"},
    )
    opener = opener or urllib.request.urlopen
    with opener(req, timeout=180) as resp:
        return resp.read()


def _make_cleanvoice_client(api_key: str):
    from cleanvoice import Cleanvoice

    try:
        return Cleanvoice(api_key=api_key)
    except TypeError:
        return Cleanvoice({"api_key": api_key})


def refine_with_cleanvoice(audio_path, api_key: str, client=None, opener=None) -> Path:
    """Enhance a finished voiceover with Cleanvoice (studio sound + normalize).

    Enhancement only: no filler/silence cutting, so timing/duration stay in sync
    with the video. Costs ~1 credit per minute of audio on the user's plan.
    """
    import urllib.request

    audio_path = Path(audio_path)
    dest = audio_path.with_name(audio_path.stem + "-cleaned" + audio_path.suffix)
    client = client or _make_cleanvoice_client(api_key)
    result = client.process(
        str(audio_path),
        remove_noise=True,
        normalize=True,
        studio_sound=True,
    )
    audio = result.audio
    download = getattr(audio, "download", None)
    if callable(download):
        download(str(dest))
    else:
        url = getattr(audio, "url", None)
        if not url:
            raise RuntimeError(f"Cleanvoice result has no download/url: {audio!r}")
        opener = opener or urllib.request.urlopen
        req = urllib.request.Request(url)
        with opener(req, timeout=300) as resp:
            dest.write_bytes(resp.read())
    if not dest.exists() or dest.stat().st_size == 0:
        raise RuntimeError("Cleanvoice produced no output file")
    return dest


def maybe_refine_voiceover(audio_path, api_key=None) -> Path:
    """Refine with Cleanvoice when a key is configured; any failure keeps the original."""
    import os

    key = api_key if api_key is not None else os.environ.get("CLEANVOICE_API_KEY", "")
    if not key:
        return Path(audio_path)
    try:
        return refine_with_cleanvoice(audio_path, key)
    except Exception as exc:  # noqa: BLE001 - enhancement is optional polish, never block the video
        print(f"Cleanvoice refinement failed, keeping original voiceover: {exc}")
        return Path(audio_path)


def _probe_duration(path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(path)],
        capture_output=True, text=True, check=True, timeout=120,
    )
    return float(json.loads(result.stdout)["format"]["duration"])


def synthesize(script, voice_name: str, out_dir) -> Path:
    import asyncio
    import os

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    eleven_key = os.environ.get("ELEVENLABS_API_KEY", "")
    eleven_voice = os.environ.get("ELEVENLABS_VOICE_ID", "")
    use_eleven = bool(eleven_key and eleven_voice)
    if eleven_key and not eleven_voice:
        print("ELEVENLABS_API_KEY set but ELEVENLABS_VOICE_ID missing; falling back to edge-tts")
    pitch_env = os.environ.get("TTS_PITCH_FACTOR", "")
    pitch = float(pitch_env) if pitch_env else (1.12 if use_eleven else 1.0)
    if pitch != 1.0 and not _has_rubberband():
        print(f"rubberband filter unavailable; skipping pitch shift ({pitch})")
        pitch = 1.0

    raw_files = []
    if use_eleven:
        try:
            model_id = os.environ.get("ELEVENLABS_MODEL_ID") or "eleven_flash_v2_5"
            for i, seg in enumerate(script):
                dest = out_dir / f"seg-{i:03d}.mp3"
                dest.write_bytes(_fetch_elevenlabs_mp3(seg.english_text, eleven_key, eleven_voice, model_id))
                raw_files.append(dest)
        except Exception as exc:  # noqa: BLE001 - e.g. 402 on free plan: never lose the video
            print(f"ElevenLabs failed ({exc}); falling back to edge-tts")
            use_eleven = False
            raw_files = []
    if not use_eleven:
        import edge_tts

        async def _save(text, dest):
            await edge_tts.Communicate(text, voice_name).save(str(dest))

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
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(raw), "-af", build_segment_filter(decision, target, pitch), "-ar", "48000", str(fitted_path)],
            capture_output=True, text=True, check=True, timeout=300,
        )
        fitted.append(fitted_path)
        concat_inputs.append(fitted_path)

    # Position narration on the real timeline: silence for the leading offset and gaps.
    # Overflow from kept-whole segments is absorbed from following gaps first.
    sequence: list[Path] = []
    carry = 0.0
    for i, (seg, gap, fitted_path) in enumerate(zip(script, timeline_gaps(script), concat_inputs)):
        g = max(0.0, gap - carry)
        carry = max(0.0, carry - gap)
        if g > 0.01:
            silence = out_dir / f"silence-{i:03d}.wav"
            subprocess.run(
                ["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=cl=stereo:r=48000", "-t", str(g), str(silence)],
                capture_output=True, text=True, check=True, timeout=120,
            )
            sequence.append(silence)
        sequence.append(fitted_path)
        target_i = max(0.1, float(seg.end) - float(seg.start))
        actual_i = _probe_duration(fitted_path)
        if actual_i > target_i:
            carry += actual_i - target_i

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
    return maybe_refine_voiceover(final)
