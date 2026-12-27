"""Ranking video system (ch2 only, strict): long-form compilations.

Multiple RedNote funny clips are trimmed to their best moment, ranked
#N..#1 (funniest LAST), burned with big countdown numbers, hit with
funny SFX on every reveal, mixed over a low Numbers bed, and posted
as LONG-FORM to ch2. Pure planning helpers + one ffmpeg render path.
"""
import subprocess
from dataclasses import dataclass
from pathlib import Path

SFX_BY_RANK = {1: "vine_boom", 2: "record_scratch", 3: "boing"}
SFX_CYCLE = ["quack", "splat", "pop", "boing", "slide_whistle"]
FONT = "C\\:/Windows/Fonts/arialbd.ttf"


@dataclass
class RankClip:
    path: str
    title: str = ""
    score: float = 0.0       # virality score (likes/views) - higher ranks better (shown last)
    start: float = 0.0       # best-window start (seconds in source)
    duration: float = 12.0   # segment length used in the ranking


def plan_ranking(clips: list[RankClip]) -> list[dict]:
    """Sort worst->best so countdown runs N..1 with the funniest last."""
    ordered = sorted(clips, key=lambda c: c.score)  # ascending: best ends last (#1)
    n = len(ordered)
    plan = []
    for idx, clip in enumerate(ordered):
        rank = n - idx
        sfx = SFX_BY_RANK.get(rank) or SFX_CYCLE[(rank - 4) % len(SFX_CYCLE)]
        plan.append({"rank": rank, "path": clip.path, "title": clip.title,
                     "start": clip.start, "duration": clip.duration, "sfx": sfx})
    return plan


def best_window(motion_scores, window_s: int = 12, exclude_first_s: int = 2) -> float:
    """Start second of the highest-motion window (1 score per second)."""
    scores = list(motion_scores or [])
    if not scores:
        return 0.0
    w = max(1, min(window_s, len(scores)))
    best_i, best_sum = exclude_first_s, -1.0
    for i in range(exclude_first_s, len(scores) - w + 1):
        s = sum(scores[i:i + w])
        if s > best_sum:
            best_sum, best_i = s, i
    return float(best_i)


def _resolve_sfx(sfx_dir, cue):
    if not sfx_dir:
        return None
    d = Path(sfx_dir)
    if not d.exists():
        return None
    hits = [p for p in d.rglob("*") if p.is_file() and cue.lower() in p.name.lower()]
    return hits[0] if hits else None


def render_ranking(clips: list[RankClip], out, sfx_dir=None, numbers: bool = True) -> Path:
    """Render the ranked long-form compilation to out (mp4, yuv420p)."""
    plan = plan_ranking(clips)
    if not plan:
        raise ValueError("no clips to rank")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)

    inputs: list[str] = []
    filters: list[str] = []
    for i, p in enumerate(plan):
        inputs += ["-i", str(p["path"])]
    sfx_inputs = []  # (input_index, cue, delay_s)
    for p in plan:
        f = _resolve_sfx(sfx_dir, p["sfx"])
        if f is not None:
            sfx_inputs.append(f)
    base_idx = len(plan)
    for f in sfx_inputs:
        inputs += ["-i", str(f)]

    numbers_idx = None
    if numbers:
        from .music import find_music

        music = find_music()
        bed = None
        if music is not None:
            bed_wav = out.parent / "_numbers-48k.wav"
            from .music import _to_wav48

            bed = _to_wav48(music, bed_wav)
            numbers_idx = base_idx + len(sfx_inputs)
            inputs += ["-stream_loop", "-1", "-i", str(bed)]

    for i, p in enumerate(plan):
        s, d = float(p["start"]), float(p["duration"])
        filters.append(
            f"[{i}:v]trim=start={s}:end={s + d},setpts=PTS-STARTPTS,"
            f"scale=2160:3840:force_original_aspect_ratio=decrease,pad=2160:3840,"
            f"drawtext=fontfile='{FONT}':text='#{p['rank']}':fontsize=110:"
            f"fontcolor=white:borderw=7:bordercolor=black:x=(w-text_w)/2:y=70,"
            f"format=yuv420p[v{i}]"
        )
        filters.append(
            f"[{i}:a]atrim=start={s}:end={s + d},asetpts=PTS-STARTPTS,"
            f"aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[a{i}]"
        )
    v_labels = "".join(f"[v{i}]" for i in range(len(plan)))
    a_labels = "".join(f"[a{i}]" for i in range(len(plan)))
    filters.append(f"{v_labels}concat=n={len(plan)}:v=1:a=0[vout]")
    filters.append(f"{a_labels}concat=n={len(plan)}:v=0:a=1[acat]")

    mix_labels = ["[acat]"]
    t_cursor = 0.0
    starts = {}
    for p in plan:
        starts[p["rank"]] = t_cursor
        t_cursor += float(p["duration"])
    for j, p in enumerate(plan):
        if j >= len(sfx_inputs):
            break
        idx = base_idx + j
        delay_ms = int(starts[p["rank"]] * 1000)
        filters.append(f"[{idx}:a]adelay={delay_ms}|{delay_ms},volume=1.3[s{j}]")
        mix_labels.append(f"[s{j}]")
    if numbers_idx is not None:
        filters.append(f"[{numbers_idx}:a]volume=0.10[bed]")
        mix_labels.append("[bed]")
    if len(mix_labels) > 1:
        filters.append(f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0[aout]")
        audio_map = "[aout]"
    else:
        audio_map = "[acat]"

    cmd = ["ffmpeg", "-y", *inputs,
           "-filter_complex", ";".join(filters),
           "-map", "[vout]", "-map", audio_map,
           "-c:v", "libx264", "-preset", "medium", "-crf", "20",
           "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
           "-shortest", str(out)]
    subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=3600)
    return out
