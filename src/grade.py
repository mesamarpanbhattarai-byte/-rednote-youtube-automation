import subprocess
from pathlib import Path

ALLOWED_FILTERS = {"eq", "curves", "colorbalance", "hue", "unsharp", "scale", "pad", "setsar", "crop", "vignette", "noise"}


class PresetError(Exception):
    pass


def build_filterchain(preset_text: str) -> str:
    tokens = []
    for line in (preset_text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name = line.split("=", 1)[0].strip()
        if name not in ALLOWED_FILTERS:
            raise PresetError(f"filter not allowed in preset: {name}")
        tokens.append(line)
    if not tokens:
        raise PresetError("empty grade preset")
    return ",".join(tokens)


def _zoom_crop_expr(zoom_windows) -> str:
    """Time-varying punch-in: dynamic scale (per-frame eval) scales up inside
    zoom windows (1/0.80) vs base (1/0.94), then fixed center crop to output.

    Newer ffmpeg crop evaluates w/h only at init (no eval option), so the
    per-frame zoom is done on scale and crop stays constant 2160x3840.
    """
    if not zoom_windows:
        return "crop=iw*0.94:ih*0.94:(iw-iw*0.94)/2:(ih-ih*0.94)/2"
    conds = "+".join(f"between(t,{float(a):.2f},{float(b):.2f})" for a, b in zoom_windows)
    factor = f"(if({conds},0.80,0.94))"
    return (f"scale=w='iw*max(2160/iw,3840/ih)/{factor}':"
            f"h='ih*max(2160/iw,3840/ih)/{factor}':eval=frame,"
            f"crop=2160:3840:(iw-2160)/2:(ih-3840)/2")


def compute_brightness(yavg: float, target: float = 0.44) -> float:
    """Auto-exposure: shift brightness so measured luma lands near target.

    Clamp keeps corrections sane (-0.18..+0.08): already-bright sources get
    pulled DOWN instead of blown out by a fixed +brightness (user complaint).
    """
    return max(-0.18, min(0.08, target - float(yavg)))


def probe_luma(video, frames: int = 60) -> float | None:
    """Mean luminance (0..1) sampled over the first `frames` frames."""
    import re

    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(video),
         "-vf", f"signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-",
         "-frames:v", str(frames), "-f", "null", "-"],
        capture_output=True, text=True, timeout=300,
    )
    vals = [float(x) for x in re.findall(r"lavfi\.signalstats\.YAVG=([0-9.]+)", r.stdout + r.stderr)]
    return (sum(vals) / len(vals) / 255.0) if vals else None


def _with_brightness(preset_text: str, brightness: float) -> str:
    import re as _re

    if _re.search(r"brightness=[-\d.]+", preset_text or ""):
        return _re.sub(r"brightness=[-\d.]+", f"brightness={brightness:.3f}", preset_text, count=1)
    return (preset_text or "") + f"\neq=brightness={brightness:.3f}"


def build_command(video, narration, out, preset_text: str, ass_path=None, zoom_windows=None, duration_s: float = 0) -> list[str]:
    chain = build_filterchain(preset_text)
    if zoom_windows:
        tokens = [t for t in chain.split(",") if not t.startswith("crop=")]
        chain = ",".join(tokens + [_zoom_crop_expr(zoom_windows)])
    # 4K always (user rule): upscale to 2160x3840 - YouTube processing/quality
    # ladder favors higher-res masters; sharpening in preset keeps edges crisp.
    vf = f"{chain},scale=2160:3840:force_original_aspect_ratio=decrease,pad=2160:3840"
    if ass_path is not None:
        # Captions burned from script ASS (file sits beside output; cwd=out parent)
        vf += f",subtitles='{Path(ass_path).name}'"
    vf += ",format=yuv420p"
    # Adaptive quality: long masters stay 4K but CRF 20 keeps files sane.
    crf = "20" if duration_s and duration_s > 180 else "17"
    return [
        "ffmpeg", "-y",
        "-i", str(Path(video).resolve()),
        "-i", str(Path(narration).resolve()),
        "-vf", vf,
        "-map", "0:v", "-map", "1:a",
        "-c:v", "libx264", "-preset", "medium", "-crf", crf,
        "-c:a", "aac", "-shortest",
        "-movflags", "+faststart",
        str(Path(out).resolve()),
    ]


def _run_bg_friendly(cmd, cwd=None, timeout=3600):
    """Run ffmpeg at BelowNormal priority so renders never starve the
    desktop (mouse cursor / UI stay smooth during long 4K encodes).
    Permanent fix for cursor lag during grading (user, Dec 30)."""
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, cwd=cwd)
    try:
        import ctypes

        ctypes.windll.kernel32.SetPriorityClass(int(proc._handle), 0x00004000)  # BELOW_NORMAL
    except Exception:
        pass
    out, err = proc.communicate(timeout=timeout)
    if proc.returncode != 0:
        raise subprocess.CalledProcessError(proc.returncode, cmd, output=out, stderr=err)
    return out, err


def render(video, narration, out, preset_text: str = None, ass_path=None, zoom_windows=None, style=None, script=None) -> Path:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    duration_s = 0.0
    exposure_target = 0.44
    if style is not None:
        from .editing_styles import STYLES, zoom_windows_for

        spec = STYLES[style]
        if float(spec.get("orig_gain", 0.0)) != 0.0:
            raise ValueError(
                f"strict source-mute rule: style {style!r} has orig_gain="
                f"{spec.get('orig_gain')!r}; RedNote source audio must stay muted")
        preset_text = spec["preset"]
        exposure_target = spec.get("exposure_target", 0.44)
        if zoom_windows is None and script:
            zoom_windows = zoom_windows_for(style, script)
    if preset_text is None:
        preset_text = Path("presets/grade.txt").read_text(encoding="utf-8")
    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
            capture_output=True, text=True, timeout=120,
        )
        duration_s = float((probe.stdout or "0").strip().splitlines()[0])
    except Exception:
        duration_s = 0.0
    # Measured auto-exposure (skill rule: grade on purpose, measured):
    # replace fixed brightness with a per-video luma correction.
    try:
        _yavg = probe_luma(video)
        if _yavg is not None:
            preset_text = _with_brightness(preset_text, compute_brightness(_yavg, target=exposure_target))
            print(f"auto-exposure: source YAVG={_yavg:.2f} -> brightness={compute_brightness(_yavg, target=exposure_target):.3f} (target {exposure_target})")
    except Exception:
        pass
    cmd = build_command(video, narration, out, preset_text, ass_path=ass_path,
                        zoom_windows=zoom_windows, duration_s=duration_s)
    _run_bg_friendly(cmd, timeout=3600, cwd=str(out.parent))
    return out


def compress_for_upload(path, max_mb: float = 200.0) -> Path:
    """Transcode oversized masters to CRF 26 (YouTube recompresses anyway)."""
    path = Path(path)
    if path.stat().st_size <= max_mb * 1e6:
        return path
    out = path.with_name(path.stem + "-upload.mp4")
    _run_bg_friendly(
        ["ffmpeg", "-y", "-i", str(path), "-c:v", "libx264", "-preset", "fast", "-crf", "26",
         "-pix_fmt", "yuv420p", "-c:a", "copy", str(out)],
        timeout=3600,
    )
    return out
