"""Captions from the final script (ASS subtitle builder).

Every rendered video gets burned-in captions timed to the narration
segments when the source/cut has none (user rule). Style: bold Arial,
white with black outline, bottom-center - readable at Shorts size.
"""
from pathlib import Path


def _ts(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def build_ass(script, play_res_x=2160, play_res_y=3840, accent="white") -> str:
    primary = "&H0000FFFF" if accent == "yellow" else "&H00FFFFFF"
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {play_res_x}",
        f"PlayResY: {play_res_y}",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,Arial,{max(32, play_res_y // 28)},{primary},&H0000FFFF,&H00000000,&H64000000,"
        "-1,0,0,0,100,100,0,0,1,4,2,2,60,60,140,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for seg in script or []:
        text = (getattr(seg, "english_text", "") or "").strip()
        if not text:
            continue
        lines.append(
            f"Dialogue: 0,{_ts(seg.start)},{_ts(seg.end)},Default,,0,0,0,,{text}"
        )
    return "\n".join(lines) + "\n"


def write_ass(script, path, accent="white") -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(build_ass(script, accent=accent), encoding="utf-8")
    return p
