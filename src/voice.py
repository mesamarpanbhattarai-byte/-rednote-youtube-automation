import json
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass
class FitDecision:
    atempo_factor: float
    pad_seconds: float
    trim_seconds: float
    fit_target: float = 0.0  # effective window incl. following gap; 0 = caller's target


def fit_plan(segments, durations: list[float]) -> list[FitDecision]:
    """Anchor each line to its timestamp window.

    Short speech is padded to its window. Over-long speech first uses the
    silence gap before the next segment, then speeds up (max 1.5x); only
    speech that still overruns after that is kept whole (never cut), which
    the anchored concat absorbs with minimal drift.
    """
    out = []
    segs = list(segments)
    for i, (seg, dur) in enumerate(zip(segs, durations)):
        window = max(0.1, float(seg.end) - float(seg.start))
        limit = float(segs[i + 1].start) if i + 1 < len(segs) else float(seg.end)
        avail = max(window, limit - float(seg.start))
        if dur <= window:
            out.append(FitDecision(atempo_factor=1.0, pad_seconds=window - dur, trim_seconds=0.0, fit_target=window))
        else:
            factor = 1.0 if dur <= avail else min(1.5, dur / avail)
            adjusted = dur / factor
            out.append(
                FitDecision(
                    atempo_factor=factor,
                    pad_seconds=max(0.0, avail - adjusted),
                    trim_seconds=max(0.0, adjusted - avail),
                    fit_target=avail,
                )
            )
    return out


def timeline_gaps(script) -> list[float]:
    """Silence before each segment: leading offset for the first, inter-segment gaps after."""
    gaps = []
    prev_end = 0.0
    for seg in script:
        gaps.append(max(0.0, float(seg.start) - prev_end))
        prev_end = float(seg.end)
    return gaps


def apply_base_speed(decision, base_speed: float):
    """Multiply a fit decision's speed by the creator's base pace factor
    (e.g. 1.3x viral Roblox narration pace). Pitch is handled separately."""
    if not base_speed or base_speed == 1.0:
        return decision
    return FitDecision(
        atempo_factor=decision.atempo_factor * base_speed,
        pad_seconds=decision.pad_seconds,
        trim_seconds=decision.trim_seconds,
        fit_target=decision.fit_target,
    )


def build_segment_filter(decision, target: float, pitch: float = 1.0) -> str:
    filters = []
    if pitch and pitch != 1.0:
        filters.append(f"rubberband=pitch={pitch}")
    if decision.atempo_factor != 1.0:
        filters.append(f"atempo={decision.atempo_factor:.4f}")
    if decision.trim_seconds and decision.trim_seconds > 0:
        # Speech still overruns even its extended window: keep it whole
        # (sentence endings are never cut).
        return ",".join(filters)
    effective = decision.fit_target or target
    filters.append(f"apad=whole_dur={effective}")
    filters.append(f"atrim=end={effective}")
    return ",".join(filters)


def _has_rubberband() -> bool:
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True, timeout=60)
        return "rubberband" in (r.stdout + r.stderr)
    except Exception:
        return False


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


def _fish_chunks(text: str, limit: int = 450) -> list[str]:
    """Split text into <=limit-char chunks at word boundaries (Fish Audio free
    requests are limited to ~500 characters)."""
    words = text.split()
    if not words:
        return [text]
    chunks: list[str] = []
    cur = ""
    for w in words:
        while len(w) > limit:  # single over-long word: hard split
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(w[:limit])
            w = w[limit:]
        nxt = f"{cur} {w}".strip()
        if len(nxt) > limit and cur:
            chunks.append(cur)
            cur = w
        else:
            cur = nxt
    if cur:
        chunks.append(cur)
    return chunks


def _fetch_fish_mp3_once(text: str, api_key: str, reference_id: str, opener=None, model: str | None = None) -> bytes:
    """One Fish Audio TTS call: POST /v1/tts, model selection via `model` HEADER."""
    import urllib.request
    import json as _json

    payload = {"text": text, "reference_id": reference_id, "format": "mp3", "mp3_bitrate": 128, "normalize": True}
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    if model:
        headers["model"] = model
    req = urllib.request.Request(
        "https://api.fish.audio/v1/tts",
        data=_json.dumps(payload).encode(),
        method="POST",
        headers=headers,
    )
    opener = opener or urllib.request.urlopen
    with opener(req, timeout=180) as resp:
        return resp.read()


def _fetch_fish_mp3(text: str, api_key: str, reference_id: str, opener=None, model: str | None = None) -> bytes:
    """Fish Audio TTS in <=450-char parts, merged (MP3 frames concatenated)."""
    parts = [_fetch_fish_mp3_once(c, api_key, reference_id, opener=opener, model=model) for c in _fish_chunks(text)]
    return b"".join(parts)


def _probe_duration(path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(path)],
        capture_output=True, text=True, check=True, timeout=120,
    )
    return float(json.loads(result.stdout)["format"]["duration"])


def chunk_segments(script, chunk_seconds: float = 15.0) -> list[list]:
    """Group consecutive segments into ~chunk_seconds continuous chunks.

    The voice is generated per chunk as flowing text (no per-line silence
    padding), then anchored to the chunk's start timestamp.
    """
    chunks: list[list] = []
    cur: list = []
    start = None
    for seg in script:
        if start is None:
            start = float(seg.start)
        if cur and float(seg.end) - start >= chunk_seconds:
            chunks.append(cur)
            cur = [seg]
            start = float(seg.start)
        else:
            cur.append(seg)
    if cur:
        chunks.append(cur)
    return chunks


def fit_chunk_plan(chunks, durations: list[float]) -> list[FitDecision]:
    """Fit each continuous chunk to its window (using the following gap),
    slowing (min 0.8x) or speeding (max 1.5x) instead of adding dead silence
    or cutting speech."""
    out = []
    for i, (chunk, dur) in enumerate(zip(chunks, durations)):
        start = float(chunk[0].start)
        window = max(0.1, float(chunk[-1].end) - start)
        limit = float(chunks[i + 1][0].start) if i + 1 < len(chunks) else float(chunk[-1].end)
        avail = max(window, limit - start)
        factor = min(1.5, max(0.8, dur / avail)) if avail > 0 else 1.0
        adjusted = dur / factor
        out.append(
            FitDecision(
                atempo_factor=factor,
                pad_seconds=max(0.0, avail - adjusted),
                trim_seconds=max(0.0, adjusted - avail),
                fit_target=avail,
            )
        )
    return out


def resolve_openvoice():
    """Return (venv_python, worker, ref) or None when OpenVoice is disabled/missing."""
    import os as _os

    if _os.environ.get("OPENVOICE_ENABLED", "").lower() not in ("1", "true", "yes"):
        return None
    py = _os.environ.get("OPENVOICE_VENV_PY", r"C:\Users\Lenovo\OpenVoice\.venv\Scripts\python.exe")
    worker = _os.environ.get("OPENVOICE_WORKER", r"C:\Users\Lenovo\OpenVoice\synth_chunks.py")
    ref = _os.environ.get("OPENVOICE_REF", r"C:\Users\Lenovo\OpenVoice\resources\example_reference.mp3")
    if Path(py).exists() and Path(worker).exists() and Path(ref).exists():
        return py, worker, ref
    return None


def _generate_openvoice(texts, out_dir) -> list[Path]:
    """Batch-generate chunk wavs with OpenVoice (local cloned voice)."""
    import json as _json
    import subprocess as _sp

    resolved = resolve_openvoice()
    if resolved is None:
        raise FileNotFoundError("OpenVoice not enabled or not installed")
    py, worker, ref = resolved
    texts_path = Path(out_dir) / "openvoice-texts.json"
    texts_path.write_text(_json.dumps(texts, ensure_ascii=False), encoding="utf-8")
    _sp.run(
        [py, "-u", worker, "--ref", ref, "--texts", str(texts_path), "--out-dir", str(out_dir)],
        check=True, timeout=3600, capture_output=True, text=True,
    )
    files = [Path(out_dir) / f"chunk-{i:03d}.wav" for i in range(len(texts))]
    missing = [f for f in files if not f.exists()]
    if missing:
        raise RuntimeError(f"OpenVoice missing outputs: {missing}")
    return files


def synthesize(script, voice_name: str, out_dir) -> Path:
    import asyncio
    import os

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    fish_key = os.environ.get("FISH_API_KEY", "")
    fish_voice = os.environ.get("FISH_VOICE_ID", "")
    use_fish = bool(fish_key and fish_voice)
    provider = "fish" if use_fish else "edge"
    # Pitch/speed from env vars (GitHub variables); plain 1.0 unless creator sets the viral recipe.
    pitch_env = os.environ.get("TTS_PITCH_FACTOR", "")
    pitch = float(pitch_env) if pitch_env else 1.0
    speed_env = os.environ.get("TTS_SPEED_FACTOR", "")
    base_speed = float(speed_env) if speed_env else 1.0
    if pitch != 1.0 and not _has_rubberband():
        print(f"rubberband filter unavailable; skipping pitch shift ({pitch})")
        pitch = 1.0

    # Continuous paragraph chunks: generated as flowing text (no per-line
    # dead-air padding), then anchored to each chunk's start timestamp.
    chunks = chunk_segments(script)
    texts = [" ".join(s.english_text for s in c) for c in chunks]

    def _generate(prov: str) -> list[Path]:
        files: list[Path] = []
        for i, text in enumerate(texts):
            dest = out_dir / f"chunk-{i:03d}.mp3"
            if prov == "fish":
                dest.write_bytes(_fetch_fish_mp3(text, fish_key, fish_voice, model=os.environ.get("FISH_MODEL") or None))
            else:
                import edge_tts

                async def _save(t, dest_=dest):
                    await edge_tts.Communicate(t, voice_name).save(str(dest_))

                asyncio.run(_save(text, dest))
            files.append(dest)
        return files

    try:
        if resolve_openvoice() is not None:
            raw_files = _generate_openvoice(texts, out_dir)
            provider = "openvoice"
        else:
            raw_files = _generate(provider)
    except Exception as exc:  # noqa: BLE001 - e.g. insufficient credit: never lose the video
        print(f"{provider} TTS failed ({exc}); falling back to edge-tts")
        provider = "edge"
        raw_files = _generate("edge")

    durations = [_probe_duration(p) for p in raw_files]
    plan = fit_chunk_plan(chunks, durations)
    fitted = []
    concat_inputs = []
    for i, (chunk, raw, decision) in enumerate(zip(chunks, raw_files, plan)):
        fitted_path = out_dir / f"fit-{i:03d}.wav"
        window = max(0.1, float(chunk[-1].end) - float(chunk[0].start))
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(raw), "-af", build_segment_filter(apply_base_speed(decision, base_speed), window, pitch), "-ar", "48000", "-ac", "1", str(fitted_path)],
            capture_output=True, text=True, check=True, timeout=300,
        )
        fitted.append(fitted_path)
        concat_inputs.append(fitted_path)

    # Anchor every chunk to its start timestamp: silence fills only up to
    # the chunk start, so rare kept-whole overflow delays the next chunk a
    # little instead of accumulating drift across the whole video.
    sequence: list[Path] = []
    cursor = 0.0
    for i, (chunk, fitted_path) in enumerate(zip(chunks, concat_inputs)):
        gap = max(0.0, float(chunk[0].start) - cursor)
        if gap > 0.01:
            silence = out_dir / f"silence-{i:03d}.wav"
            subprocess.run(
                ["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=cl=mono:r=48000", "-t", str(gap), str(silence)],
                capture_output=True, text=True, check=True, timeout=120,
            )
            sequence.append(silence)
        sequence.append(fitted_path)
        cursor += gap + _probe_duration(fitted_path)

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
