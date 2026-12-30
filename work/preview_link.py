"""Generic staged preview builder. Usage:
python work/preview_link.py <stage> <note_id> <url>
Stages: segments|rewrite|critics|first30|metadata|voice|grade
Preview only - never uploads. Music bed (Numbers) mixed in voice stage.
"""
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
for line in Path(".env").read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())
for _k in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN"):
    os.environ.setdefault(_k, "preview-local")

from src.config import Settings
from src.queue import QueueItem
from src.download import download_video
from src.transcribe import transcribe, Segment
from src.frames import extract_frames
from src.rewrite import ScriptSegment, _rewrite_prompt, parse_script_json, _retime_to, Metadata
from src.critique import build_providers, critique_and_revise_script, critique_and_revise_metadata
from src.first30 import apply_first30_fixes, simulate_first30
from src.research import research_metadata_with_settings
from src.voice import synthesize
from src.music import find_music, mix_bed
from src.grade import render
from src.mistakes import MistakeRegister

def log(*a):
    print(*a, flush=True)

stage = sys.argv[1]
NOTE = sys.argv[2]
URL = sys.argv[3]
VIDEO_DIR = Path("work") / NOTE
VIDEO_DIR.mkdir(parents=True, exist_ok=True)
VIDEO = VIDEO_DIR / "video.mp4"
CACHE = Path("work") / f"preview-{NOTE[:8]}-cache"
CACHE.mkdir(parents=True, exist_ok=True)
settings = Settings.from_env()
settings.gemini_api_key = ""
os.environ.pop("GEMINI_API_KEY", None)


def fine_segments():
    sp = CACHE / "segments-fine.json"
    if sp.exists():
        return [Segment(**d) for d in json.loads(sp.read_text(encoding="utf-8"))]
    tp = CACHE / "transcript.json"
    if tp.exists():
        raw = [Segment(**d) for d in json.loads(tp.read_text(encoding="utf-8"))]
    else:
        raw = transcribe(VIDEO, settings.whisper_model)
        tp.write_text(json.dumps([s.to_dict() for s in raw], ensure_ascii=False, indent=1), encoding="utf-8")
    out = []
    for seg in raw:
        clauses = [c.strip() for c in re.split(r"(?<=[ã€‚ï¼ï¼Ÿï¼›ï¼Œã€.!?;,])", seg.text) if c.strip()] or [seg.text]
        total = max(1, sum(len(c) for c in clauses))
        t, span = seg.start, seg.end - seg.start
        for c in clauses:
            dur = span * len(c) / total
            out.append(Segment(start=t, end=t + dur, text=c))
            t += dur
    merged = []
    for s in out:
        if merged and (s.end - s.start) < 1.2:
            merged[-1] = Segment(merged[-1].start, s.end, merged[-1].text + s.text)
        else:
            merged.append(s)
    sp.write_text(json.dumps([s.to_dict() for s in merged], ensure_ascii=False, indent=1), encoding="utf-8")
    log("fine segments:", len(merged))
    return merged


def load_script(name):
    return [ScriptSegment(**d) for d in json.loads((CACHE / name).read_text(encoding="utf-8"))]


def save_script(name, script):
    (CACHE / name).write_text(json.dumps([s.__dict__ for s in script], ensure_ascii=False, indent=1), encoding="utf-8")


if stage == "segments":
    if not VIDEO.exists():
        item = QueueItem(url=URL, note_id=NOTE, raw_line=URL, style="roblox")
        try:
            got = download_video(item, settings.rednote_cookie, VIDEO_DIR)
            if Path(got) != VIDEO:
                import shutil
                shutil.copyfile(got, VIDEO)
        except Exception as exc:
            log("primary download failed, yt-dlp fallback:", str(exc)[:120])
            import shutil
            import subprocess
            import urllib.request

            ytdlp = shutil.which("yt-dlp") or r"C:\Users\Lenovo\AppData\Roaming\uv\tools\claude-eyes\Scripts\yt-dlp.exe"
            req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                final_url = resp.geturl()
            log("resolved:", final_url[:120])
            # xhslink often redirects to a login-error page whose redirectPath
            # param carries the real discovery URL + xsec_token. Use that.
            from urllib.parse import parse_qs, quote, unquote, urlparse

            qs = parse_qs(urlparse(final_url).query)
            target = final_url
            if qs.get("redirectPath"):
                inner = urlparse(unquote(qs["redirectPath"][0]))
                iq = parse_qs(inner.query)
                note = inner.path.rstrip("/").split("/")[-1]
                token = iq.get("xsec_token", [""])[0]
                if note and token:
                    target = (f"https://www.xiaohongshu.com/discovery/item/{note}"
                              f"?xsec_token={quote(token)}&xsec_source=pc_search&type=video")
                    log("direct target:", target[:140])
            subprocess.run(
                [ytdlp, "--no-playlist", "-f", "bv*[height<=720]+ba/b[height<=720]/b",
                 "-o", str(VIDEO_DIR / "video.%(ext)s"), target],
                check=True, timeout=600,
            )
            _cands = sorted(VIDEO_DIR.glob("video.*"))
            if _cands and not VIDEO.exists():
                import shutil as _sh

                _sh.copyfile(_cands[0], VIDEO)
            assert VIDEO.exists(), "yt-dlp fallback produced no video file"
    log("video:", VIDEO, round(VIDEO.stat().st_size / 1e6, 2), "MB")
    segs = fine_segments()
    fp = CACHE / "frames"
    if not list(fp.glob("*.jpg")):
        extract_frames(VIDEO, fp)
    log("frames:", len(list(fp.glob("*.jpg"))), "segments:", len(segs))
    # Video identifier: classify transcript -> auto-route queue room item.
    try:
        from src.classifier import classify as _classify
        from src.queue_room import QueueRoom as _QR

        _verdict = _classify(" ".join(s.text for s in segs))
        log("IDENTIFIER:", _verdict["category"], "->", _verdict["channel"], _verdict["style"],
            "|", _verdict["reason"])
        if _verdict["channel"]:
            _room = _QR(path="state/queue-room.json")
            _it = _room.get(NOTE)
            if _it is not None:
                _it.channel, _it.style = _verdict["channel"], _verdict["style"]
                _room.save()
                log("queue room routed:", NOTE, "->", _verdict["channel"], _verdict["style"])
    except Exception as _exc:
        log("identifier skipped:", _exc)
    for s in segs[:5]:
        log(f"[{s.start:.1f}-{s.end:.1f}] {s.text[:60]}")

elif stage == "rewrite":
    segments = fine_segments()
    sp = CACHE / "script-draft.json"
    if sp.exists():
        log("rewrite CACHED", len(load_script("script-draft.json")))
    else:
        providers = [p for p in build_providers() if p.name != "gemini"]
        log("rewrite providers:", [p.name for p in providers])
        out, CH = [], 8
        for i in range(0, len(segments), CH):
            chunk = segments[i:i + CH]
            parsed = None
            for attempt in range(3):
                for provider in providers:
                    try:
                        cand = parse_script_json(provider.call(_rewrite_prompt(chunk)))
                    except Exception as exc:
                        log(f" chunk@{i} {provider.name} err: {str(exc)[:90]}")
                        continue
                    parsed = _retime_to(cand, chunk)
                    if parsed is not None:
                        break
                    log(f" chunk@{i} {provider.name} wrong-count {len(cand)}!={len(chunk)}")
                if parsed is not None:
                    break
                log(f" chunk@{i} attempt {attempt+1} failed")
            if parsed is None:
                raise SystemExit(f"rewrite chunk failed at segment {i}")
            out.extend(parsed)
            log(f" chunk@{i} done")
        save_script("script-draft.json", out)
        log("rewrite done", len(out))

elif stage == "critics":
    cp = CACHE / "script-final.json"
    if cp.exists():
        log("critics CACHED", len(load_script("script-final.json")))
    else:
        script = critique_and_revise_script(load_script("script-draft.json"), fine_segments(), settings)
        save_script("script-final.json", script)
        log("critics done", len(script))

elif stage == "first30":
    fp30 = CACHE / "script-first30.json"
    if fp30.exists():
        log("first30 CACHED")
    else:
        script = load_script("script-final.json")
        before = simulate_first30(script)
        log("first30 BEFORE hook:", before["hook_score"], "skip:", before["est_skip_rate_first30"])
        if before["hook_score"] < 60:
            MistakeRegister().record("weak_hook_first30", "First-30s hook weak - casual scroller leaves early",
                                     evidence=f"hook={before['hook_score']} skip={before['est_skip_rate_first30']}", video_id=NOTE)
        script = apply_first30_fixes(script, api_key=settings.gemini_api_key)
        after = simulate_first30(script)
        log("first30 AFTER hook:", after["hook_score"], "skip:", after["est_skip_rate_first30"])
        # Retention Engine (Jack Craig + Zack formulas): score + deterministic fixes.
        try:
            from src.retention_engine import apply_retention_fixes, score_script

            _before = score_script(script)
            script = apply_retention_fixes(script)
            _after = score_script(script)
            log(f"retention score: {_before['score']} -> {_after['score']} issues={_after['issues']}")
        except Exception as exc:
            log("retention engine skipped:", str(exc)[:120])
        save_script("script-first30.json", script)

elif stage == "metadata":
    mp = CACHE / "metadata.json"
    if mp.exists():
        log("metadata CACHED:", json.loads(mp.read_text(encoding="utf-8"))["title"])
    else:
        script = load_script("script-first30.json")
        metadata = research_metadata_with_settings(script, settings)
        # Save BEFORE the slow critique panel so a timeout never loses metadata.
        mp.write_text(json.dumps(metadata.__dict__, ensure_ascii=False, indent=1), encoding="utf-8")
        log("metadata saved pre-critique:", metadata.title)
        try:
            metadata = critique_and_revise_metadata(metadata, script, settings)
            mp.write_text(json.dumps(metadata.__dict__, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception as exc:
            log("metadata critique skipped:", str(exc)[:120])
        reg = MistakeRegister()
        if len(metadata.title or "") > 60:
            reg.record("title_over_60", "Title over 60 chars - truncated on mobile, keyword buried",
                       evidence=f"title={len(metadata.title)}: {metadata.title[:60]}", video_id=NOTE)
        if len(metadata.tags or []) < 10:
            reg.record("few_tags", "Fewer than 10 tags / almost no long-tail tags",
                       evidence=f"tags={len(metadata.tags or [])}", video_id=NOTE)
        if len(metadata.description or "") < 600:
            reg.record("thin_description", "Description under ~600 chars, weak for search",
                       evidence=f"desc_len={len(metadata.description or '')}", video_id=NOTE)
        log("blocking mistakes:", [b.id for b in reg.blocking()])
        mp.write_text(json.dumps(metadata.__dict__, ensure_ascii=False, indent=1), encoding="utf-8")
        log("metadata done:", metadata.title)
        log("tags:", metadata.tags)

elif stage == "voice":
    vp = CACHE / "voiceover.mp3"
    if vp.exists():
        log("voice CACHED")
    else:
        script = load_script("script-first30.json")
        narration = synthesize(script, settings.tts_voice, CACHE / "voice")
        import shutil
        shutil.copyfile(narration, vp)
        log("voice done")
    music = find_music() if os.environ.get("NO_MUSIC", "").lower() not in ("1", "true", "yes") else None
    base_audio = vp
    if music is not None:
        mixed = CACHE / "voiceover-numbers.wav"
        if not mixed.exists():
            mix_bed(vp, mixed, music)
        base_audio = mixed
        log("music bed Numbers mixed:", mixed)
    # STRICT SOURCE MUTE (Dec 30): never cache the final audio across rule
    # changes - always regenerate so no stale source-BGM mix can survive.
    from src.music import mix_original

    final_audio = CACHE / "voiceover-final.wav"
    mix_original(base_audio, VIDEO, final_audio)
    log("source muted (strict) - narration + Numbers only:", final_audio)

elif stage == "grade":
    metadata = Metadata(**json.loads((CACHE / "metadata.json").read_text(encoding="utf-8")))
    outp = CACHE / "preview-final.mp4"
    if not outp.exists():
        narration = CACHE / "voiceover-final.wav"
        if not narration.exists():
            narration = CACHE / "voiceover-numbers.wav"
        if not narration.exists():
            narration = CACHE / "voiceover.mp3"
        preset = Path("presets/grade.txt").read_text(encoding="utf-8")
        from src.captions import write_ass
        from src.editing_styles import resolve_style
        from src.queue_room import QueueRoom

        _script_now = load_script("script-first30.json")
        _chan = "main"
        try:
            _room_it = QueueRoom(path="state/queue-room.json").get(NOTE)
            _chan = _room_it.channel if _room_it else "main"
        except Exception:
            pass
        _style = resolve_style(_chan, " ".join(s.english_text for s in _script_now[:4]))
        ass = write_ass(_script_now, CACHE / "captions.ass",
                        accent="yellow" if _style == "pop_ranking" else "white")
        log("editing style:", _style, "channel:", _chan)
        render(VIDEO, narration, outp, style=_style, ass_path=ass, script=_script_now)
        log("grade done (4K + burned captions)")
        # Whole-video critic: analyze + auto-fix loudness, save report.
        try:
            from src.video_critic import critique_and_fix

            final_path, report = critique_and_fix(outp, load_script("script-first30.json"))
            (CACHE / "video-critic.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
            if Path(final_path) != outp and Path(final_path).exists():
                import shutil as _sh

                _sh.move(str(final_path), str(outp))
            log("video critic issues:", [i["code"] for i in report["issues"]])
        except Exception as exc:
            log("video critic skipped:", str(exc)[:160])
    script = load_script("script-first30.json")
    log("PREVIEW_DONE", outp, round(outp.stat().st_size / 1e6, 2), "MB")
    log("TITLE:", metadata.title)
    log("TAGS:", metadata.tags)
    for s in script[:5]:
        log(f"  [{s.start:.1f}-{s.end:.1f}] {s.english_text[:110]}")

else:
    raise SystemExit(f"unknown stage {stage}")

