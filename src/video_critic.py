"""Whole-video critic: analyze the RENDERED video and fix what's safe.

Critical checks (user rules):
- format: 4K vertical (2160x3840), yuv420p, H.264
- loudness: integrated LUFS near -14 (YouTube) - auto-fixed with loudnorm
- sync: rendered duration vs script end (voiceover/scene mismatch drift)
- cuts/camera: frozen-frame and black stretches flagged with timestamps
- captions: missing subtitle/burned captions flagged (pipeline burns them)

Fixes applied here are audio-only (loudness) so video pixels never
re-encode/degrade. Caption burning happens at grade time (grade.render).
"""
import json
import re
import subprocess
from pathlib import Path

TARGET_LUFS = -14.0


def _probe(path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
        capture_output=True, text=True, timeout=180, check=True,
    ).stdout
    return json.loads(out)


def _loudness(path) -> float | None:
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True, text=True, timeout=600,
    )
    vals = re.findall(r"I:\s*(-?\d+\.\d+) LUFS", r.stderr)
    return float(vals[-1]) if vals else None


def _spans(path, vf) -> list[dict]:
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-vf", vf, "-f", "null", "-"],
        capture_output=True, text=True, timeout=900,
    )
    spans = []
    for m in re.finditer(r"(freeze|black)_(start|end|duration):\s*([0-9.]+)", r.stderr):
        spans.append({"type": m.group(1), "event": m.group(2), "at_s": float(m.group(3))})
    return spans


def analyze_video(path, script=None) -> dict:
    path = Path(path)
    info = _probe(path)
    fmt = info.get("format") or {}
    streams = info.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), {})
    subs = [s for s in streams if s.get("codec_type") == "subtitle"]
    duration = float(fmt.get("duration", 0) or 0)
    w, h = int(v.get("width", 0) or 0), int(v.get("height", 0) or 0)
    issues = []
    if (w, h) != (2160, 3840):
        issues.append({"code": "NOT_4K", "detail": f"{w}x{h} (expected 2160x3840)"})
    if v.get("pix_fmt") != "yuv420p":
        issues.append({"code": "PIX_FMT", "detail": f"pix_fmt={v.get('pix_fmt')} (expected yuv420p)"})
    if script:
        script_end = float(script[-1].end) if script else 0.0
        if script_end and abs(duration - script_end) > 2.5:
            issues.append({"code": "SYNC_DRIFT",
                           "detail": f"video {duration:.1f}s vs script end {script_end:.1f}s (voiceover/scene mismatch)"})
    lufs = _loudness(path)
    if lufs is not None and abs(lufs - TARGET_LUFS) > 1.5:
        issues.append({"code": "LOUDNESS", "detail": f"integrated {lufs:.1f} LUFS (target -14)"})
    freezes = [s for s in _spans(path, "freezedetect=n=0.003:d=2") if s["event"] == "start"]
    if freezes:
        issues.append({"code": "FROZEN_CUTS", "detail": f"frozen stretches at {[round(f['at_s'],1) for f in freezes]}s"})
    blacks = [s for s in _spans(path, "blackdetect=d=1:pic_th=0.98:pix_th=0.10") if s["event"] == "start"]
    if blacks:
        issues.append({"code": "BLACK_CUTS", "detail": f"black stretches at {[round(b['at_s'],1) for b in blacks]}s"})
    if not subs:
        issues.append({"code": "NO_CAPTIONS", "detail": "no subtitle stream (burned captions expected from grade)"})
    return {"path": str(path), "duration_s": duration, "width": w, "height": h,
            "pix_fmt": v.get("pix_fmt"), "lufs": lufs, "issues": issues}


def fix_loudness(path, out=None) -> Path:
    """Audio-only loudnorm pass to -14 LUFS (video stream copied)."""
    path = Path(path)
    out = Path(out) if out else path.with_name(path.stem + "-fixed.mp4")
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(path),
         "-af", f"loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=11",
         "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
         "-movflags", "+faststart", str(out)],
        capture_output=True, text=True, check=True, timeout=1800,
    )
    return out


def critique_and_fix(path, script=None) -> tuple[Path, dict]:
    """Analyze; auto-fix loudness when needed. Returns (final_path, report)."""
    report = analyze_video(path, script)
    final = Path(path)
    codes = {i["code"] for i in report["issues"]}
    if "LOUDNESS" in codes:
        fixed = fix_loudness(path)
        report["fixed"] = {"loudness": str(fixed)}
        final = fixed
        report["after"] = analyze_video(final, script)
    report["final_path"] = str(final)
    return final, report
