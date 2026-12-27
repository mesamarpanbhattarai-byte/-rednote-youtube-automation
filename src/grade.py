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


def build_command(video, narration, out, preset_text: str, ass_path=None) -> list[str]:
    chain = build_filterchain(preset_text)
    # 4K always (user rule): upscale to 2160x3840 - YouTube processing/quality
    # ladder favors higher-res masters; sharpening in preset keeps edges crisp.
    vf = f"{chain},scale=2160:3840:force_original_aspect_ratio=decrease,pad=2160:3840"
    if ass_path is not None:
        # Captions burned from script ASS (file sits beside output; cwd=out parent)
        vf += f",subtitles='{Path(ass_path).name}'"
    vf += ",format=yuv420p"
    return [
        "ffmpeg", "-y",
        "-i", str(video),
        "-i", str(narration),
        "-vf", vf,
        "-map", "0:v", "-map", "1:a",
        "-c:v", "libx264", "-preset", "medium", "-crf", "17",
        "-c:a", "aac", "-shortest",
        "-movflags", "+faststart",
        str(out),
    ]


def render(video, narration, out, preset_text: str, ass_path=None) -> Path:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = build_command(video, narration, out, preset_text, ass_path=ass_path)
    # subtitles filter resolves relative to cwd; run beside the output file.
    subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=1800, cwd=str(out.parent))
    return out
