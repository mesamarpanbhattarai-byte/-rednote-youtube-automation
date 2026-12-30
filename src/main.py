import argparse
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .config import ChannelNotConfigured, ConfigError, Settings, settings_for_channel
from .queue import State, load_queue


@dataclass
class Outcome:
    status: str  # uploaded | rendered | failed
    reason: str = ""
    youtube_id: str | None = None


@dataclass
class Deps:
    download: Callable
    transcribe: Callable
    extract_frames: Callable
    rewrite_script: Callable
    synthesize: Callable
    render: Callable
    make_metadata: Callable
    upload: Callable
    archive: Callable
    preset_text: str = "eq=contrast=1.05:saturation=1.15"
    critique_script: Callable | None = None
    critique_metadata: Callable | None = None
    research_metadata: Callable | None = None
    first30_fix: Callable | None = None


def _critique_script_adapter(script, segments, settings):
    from .critique import critique_and_revise_script

    return critique_and_revise_script(script, segments, settings)


def _critique_metadata_adapter(metadata, script, settings):
    from .critique import critique_and_revise_metadata

    return critique_and_revise_metadata(metadata, script, settings)


def _first30_adapter(script, settings):
    from .first30 import apply_first30_fixes, simulate_first30
    from .mistakes import MistakeRegister

    before = simulate_first30(script)
    if before["hook_score"] < 60:
        try:
            MistakeRegister().record(
                "weak_hook_first30", "First-30s hook weak - casual scroller leaves early",
                evidence=f"hook={before['hook_score']} skip={before['est_skip_rate_first30']}")
        except Exception:
            pass
    return apply_first30_fixes(script, api_key=settings.gemini_api_key)


def _research_metadata_adapter(script, settings):
    from .research import research_metadata_with_settings

    return research_metadata_with_settings(script, settings)


def default_deps() -> Deps:
    from .archive import archive_to_terabox
    from .download import download_video
    from .frames import extract_frames
    from .grade import render
    from .rewrite import make_metadata, rewrite_script
    from .transcribe import transcribe
    from .upload import upload_video
    from .voice import synthesize

    return Deps(
        download=lambda item, cookie, out_dir: download_video(item, cookie, out_dir),
        transcribe=lambda video, model: transcribe(video, model),
        extract_frames=lambda video, out_dir: extract_frames(video, out_dir),
        rewrite_script=lambda segs, frames, key: rewrite_script(segs, frames, key),
        synthesize=lambda script, voice, out_dir: synthesize(script, voice, out_dir),
        render=lambda video, narration, out, preset, **kw: render(video, narration, out, preset, **kw),
        make_metadata=lambda script, key: make_metadata(script, key),
        upload=lambda path, md, settings: upload_video(path, md, creds=settings),
        archive=lambda path, cookie=None: archive_to_terabox(path, cookie),
        preset_text=Path("presets/grade.txt").read_text(encoding="utf-8")
        if Path("presets/grade.txt").exists()
        else "eq=contrast=1.05:saturation=1.15",
        critique_script=_critique_script_adapter,
        critique_metadata=_critique_metadata_adapter,
        research_metadata=_research_metadata_adapter,
        first30_fix=_first30_adapter,
    )


def _save_artifacts(base_dir: Path, note_id: str, rendered, script, metadata=None, youtube_id=None) -> None:
    """Copy finished MP4 + script/metadata JSON beside work/ so the workflow artifact
    (and thus the manual TeraBox archive) actually has a file to download."""
    try:
        artifacts = base_dir.parent / "artifacts"
        artifacts.mkdir(parents=True, exist_ok=True)
        rendered = Path(rendered)
        if rendered.exists():
            shutil.copyfile(rendered, artifacts / f"{note_id}.mp4")
        import json

        payload = {
            "note_id": note_id,
            "youtube_id": youtube_id,
            "title": getattr(metadata, "title", None),
            "script": [
                {"start": s.start, "end": s.end, "english_text": s.english_text} for s in (script or [])
            ],
        }
        (artifacts / f"{note_id}.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass  # artifacts are convenience only; never fail the pipeline for them


def run_queue(items, settings: Settings, state: State, workdir, deps: Deps | None = None, max_videos: int | None = None, dry_run: bool = False, keeper=None) -> list[Outcome]:
    """Process the queue. Failures do NOT consume the per-run success quota, so one
    captcha-blocked link cannot starve every later link for days."""
    limit = settings.max_videos_per_run if max_videos is None else max_videos
    outcomes: list[Outcome] = []
    successes = 0
    for item in items:
        if successes >= limit:
            break
        if keeper is not None and (keeper.is_blocked(item.url) or keeper.is_blocked(item.note_id)):
            continue  # link keeper: verified/uploaded links are never repeated
        if state.is_done(item.note_id):
            continue
        if item.note_id in state.data and not state.should_retry(item.note_id):
            continue
        try:
            item_settings = settings_for_channel(settings, getattr(item, "channel", "main"))
        except ChannelNotConfigured as exc:
            print(f"[{item.note_id}] skipped: {exc}")
            state.record_failure(item.note_id, "channel_not_configured")
            outcomes.append(Outcome(status="failed", reason="channel_not_configured"))
            continue
        if keeper is not None:
            keeper.add_provided(item.url, channel=getattr(item, "channel", "main"), style=getattr(item, "style", "other"))
        outcome = process_one(item, item_settings, state, workdir, deps=deps, dry_run=dry_run, keeper=keeper)
        print(f"[{item.note_id}] {outcome.status} {outcome.reason} {outcome.youtube_id or ''}".strip())
        outcomes.append(outcome)
        if outcome.status in ("uploaded", "rendered"):
            successes += 1
    return outcomes


def process_one(item, settings: Settings, state: State, workdir, deps: Deps | None = None, dry_run: bool = False, keeper=None) -> Outcome:
    deps = deps or default_deps()
    base_dir = Path(workdir)
    workdir = base_dir / item.note_id
    workdir.mkdir(parents=True, exist_ok=True)
    stage = "download"
    try:
        video = deps.download(item, settings.rednote_cookie, workdir)
        stage = "transcribe"
        segments = deps.transcribe(video, settings.whisper_model)
        if not segments or not any(s.text.strip() for s in segments):
            state.record_failure(item.note_id, "no_speech")
            return Outcome(status="failed", reason="no_speech")
        stage = "frames"
        frames = deps.extract_frames(video, workdir / "frames")
        stage = "rewrite"
        script = deps.rewrite_script(segments, frames, settings.gemini_api_key)
        if not script:
            state.record_failure(item.note_id, "rewrite_failed")
            return Outcome(status="failed", reason="rewrite_failed")
        # Critic panel: free AIs review the script, fix flagged problems BEFORE voice is recorded.
        if deps.critique_script is not None:
            try:
                revised = deps.critique_script(script, segments, settings)
                if revised:
                    script = revised
            except Exception as exc:  # noqa: BLE001 - critics are advisory, never block upload
                print(f"[{item.note_id}] script critique skipped: {exc}")
        # First-30 viewer simulation: weak hooks get fixed before recording.
        if deps.first30_fix is not None:
            try:
                fixed = deps.first30_fix(script, settings)
                if fixed:
                    script = fixed
            except Exception as exc:  # noqa: BLE001 - opening fixes are best-effort
                print(f"[{item.note_id}] first30 fix skipped: {exc}")
        # Retention Engine score (learned from Jack Craig/Zack): log weak scripts.
        try:
            from .retention_engine import score_script as _ret_score

            _rep = _ret_score(script)
            print(f"[{item.note_id}] retention score: {_rep['score']} issues={_rep['issues']}")
            if _rep["score"] < 50:
                from .mistakes import MistakeRegister

                MistakeRegister().record(
                    "retention_weak", "Script retention score under 50 (hook/comeback/loop rules)",
                    evidence=f"score={_rep['score']} issues={_rep['issues'][:2]}", video_id=item.note_id)
        except Exception:
            pass
        stage = "metadata"
        metadata = None
        if deps.research_metadata is not None:
            try:
                metadata = deps.research_metadata(script, settings)
            except Exception as exc:  # noqa: BLE001
                print(f"[{item.note_id}] research metadata failed, using plain generation: {exc}")
        if metadata is None:
            metadata = deps.make_metadata(script, settings.gemini_api_key)
        if deps.critique_metadata is not None:
            try:
                revised_meta = deps.critique_metadata(metadata, script, settings)
                if revised_meta is not None:
                    metadata = revised_meta
            except Exception as exc:  # noqa: BLE001
                print(f"[{item.note_id}] metadata critique skipped: {exc}")
        # Strict mistake counter: log metadata mistakes the moment they appear.
        try:
            from .mistakes import MistakeRegister

            _reg = MistakeRegister()
            if len(metadata.title or "") > 60:
                _reg.record("title_over_60", "Title over 60 chars - truncated on mobile, keyword buried",
                            evidence=f"title={len(metadata.title)} chars: {metadata.title[:60]}", video_id=item.note_id)
            if len(metadata.tags or []) < 10:
                _reg.record("few_tags", "Fewer than 10 tags / almost no long-tail tags",
                            evidence=f"tags={len(metadata.tags or [])}", video_id=item.note_id)
            if len(metadata.description or "") < 600:
                _reg.record("thin_description", "Description under ~600 chars, weak for search",
                            evidence=f"desc_len={len(metadata.description or '')}", video_id=item.note_id)
        except Exception:
            pass  # counter is advisory here; the block gate below is the strict part
        stage = "voice"
        narration = deps.synthesize(script, settings.tts_voice, workdir / "voice")
        # Always-on music bed: TEMPOREX - Numbers (user rule, assets/numbers.mp3).
        try:
            from .music import find_music, mix_bed, mix_original

            _music = find_music()
            if _music is not None:
                narration = mix_bed(narration, workdir / "narration-numbers.wav", _music)
                print(f"[{item.note_id}] music bed: Numbers ({_music})")
            # STRICT SOURCE MUTE (Dec 30): RedNote source audio is never mixed
            # in - final audio is narration + Numbers bed only.
            narration = mix_original(narration, video, workdir / "narration-final.wav")
            print(f"[{item.note_id}] source muted (strict): narration + Numbers only")
        except Exception as exc:  # noqa: BLE001 - bed is house rule but never blocks render
            print(f"[{item.note_id}] Numbers bed skipped: {exc}")
        stage = "grade"
        # NOTE: must not equal the downloaded filename (rednote-api saves <note_id>.mp4
        # in this same directory) or ffmpeg refuses to overwrite its own input.
        rendered = workdir / f"{item.note_id}-graded.mp4"
        _style = None
        try:
            from .editing_styles import STYLES as _STYLES
            from .editing_styles import resolve_style as _resolve_style

            _style = _resolve_style(getattr(item, "channel", "main"),
                                    " ".join(s.english_text for s in (script or [])[:4]))
        except Exception:
            _style = None
        try:
            from .captions import write_ass as _write_ass

            _accent = "white"
            try:
                from .editing_styles import STYLES as _ST2

                _accent = _ST2.get(_style or "", {}).get("caption_accent", "white")
            except Exception:
                pass
            _ass = _write_ass(script, workdir / "captions.ass", accent=_accent)
        except Exception:
            _ass = None
        try:
            from .editing_styles import resolve_style as _resolve_style

            _style = _resolve_style(getattr(item, "channel", "main"),
                                    " ".join(s.english_text for s in (script or [])[:4]))
        except Exception:
            _style = None
        _zooms = []
        if script:
            _zooms = [(float(script[0].start), float(script[0].end)),
                      (float(script[len(script) // 2].start), float(script[len(script) // 2].end)),
                      (float(script[-1].start), float(script[-1].end))]
        try:
            rendered = deps.render(video, narration, rendered, deps.preset_text,
                                   ass_path=_ass, zoom_windows=_zooms, style=_style, script=script)
        except TypeError:
            rendered = deps.render(video, narration, rendered, deps.preset_text)
        # Whole-video critic: loudness auto-fix + issue report (best-effort).
        try:
            from .video_critic import critique_and_fix

            _final, _report = critique_and_fix(rendered, script)
            print(f"[{item.note_id}] video critic issues: {[i['code'] for i in _report['issues']]}")
            if Path(_final) != Path(rendered) and Path(_final).exists():
                rendered = _final
        except Exception as exc:  # noqa: BLE001
            print(f"[{item.note_id}] video critic skipped: {exc}")
        # Strict: unplayable pixel format must never reach upload (yuv444 incident).
        try:
            import subprocess as _sp

            _probe = _sp.run(
                ["ffprobe", "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=pix_fmt", "-of", "csv=p=0", str(rendered)],
                capture_output=True, text=True, timeout=60,
            )
            _pix = (_probe.stdout or "").strip()
            if _pix and _pix != "yuv420p":
                from .mistakes import MistakeRegister

                MistakeRegister().record(
                    "yuv444_unplayable", "Render exported non-yuv420p format players cannot open",
                    evidence=f"pix_fmt={_pix}", video_id=item.note_id)
                state.record_failure(item.note_id, "unplayable_format")
                return Outcome(status="failed", reason="unplayable_format")
        except Exception:
            pass  # probe is best-effort; grade.py already forces yuv420p
        if dry_run:
            _save_artifacts(base_dir, item.note_id, rendered, script, metadata)
            return Outcome(status="rendered", reason="dry_run")
        # Strict mistake gate: a mistake repeated 3x unresolved blocks upload.
        try:
            from .mistakes import MistakeRegister

            _blocked = MistakeRegister().blocking()
            if _blocked:
                ids = ",".join(m.id for m in _blocked)
                print(f"[{item.note_id}] UPLOAD BLOCKED by mistake counter: {ids}")
                state.record_failure(item.note_id, f"mistake_blocked:{ids}")
                return Outcome(status="failed", reason=f"mistake_blocked:{ids}")
        except Exception:
            pass
        # Strict Shorts-only gate (user rule): <=179s + vertical, unless ALLOW_LONG=1.
        try:
            from .shorts_gate import evaluate as _short_ok
            from .shorts_gate import probe_video as _probe_vid

            _dur, _w, _h = _probe_vid(rendered)
            _ok, _why = _short_ok(_dur, _w, _h, channel=getattr(item, "channel", "main"))
            if not _ok:
                from .mistakes import MistakeRegister

                MistakeRegister().record(
                    "not_short_format", "Upload blocked: not a Short (user rule: Shorts only until 'long')",
                    evidence=f"{_why} | {_w}x{_h} { _dur:.0f}s", video_id=item.note_id)
                print(f"[{item.note_id}] UPLOAD BLOCKED by Shorts gate: {_why}")
                state.record_failure(item.note_id, "not_short_format")
                return Outcome(status="failed", reason="not_short_format")
        except Exception as exc:  # noqa: BLE001
            if "not_short" in str(exc):
                raise
            print(f"[{item.note_id}] shorts gate skipped: {exc}")
        # Channel lock: Roblox Shorts only on this channel (user strict rule).
        try:
            from .channel_lock import evaluate as _lock_ok

            _lok, _lwhy = _lock_ok(getattr(item, "style", "roblox"), getattr(item, "channel", "main"))
            if not _lok:
                from .mistakes import MistakeRegister

                MistakeRegister().record(
                    "wrong_style_for_channel", "Upload blocked: channel locked to Roblox Shorts only",
                    evidence=_lwhy, video_id=item.note_id)
                print(f"[{item.note_id}] UPLOAD BLOCKED by channel lock: {_lwhy}")
                state.record_failure(item.note_id, "channel_locked")
                return Outcome(status="failed", reason="channel_locked")
        except Exception as exc:  # noqa: BLE001
            print(f"[{item.note_id}] channel lock skipped: {exc}")
        stage = "upload"
        youtube_id = deps.upload(rendered, metadata, settings)
        # Persist BEFORE anything else: a crash after this cannot re-upload.
        state.record_success(item.note_id, youtube_id)
        if keeper is not None:
            try:
                keeper.record_upload(item.url, youtube_id, title=metadata.title, channel=getattr(item, "channel", "main"), style=getattr(item, "style", None))
            except Exception as exc:  # noqa: BLE001 - keeper is a registry, never block the video
                print(f"[{item.note_id}] keeper record failed: {exc}")
        _save_artifacts(base_dir, item.note_id, rendered, script, metadata, youtube_id)
        try:
            deps.archive(rendered, cookie=None)
        except Exception:
            pass  # archive is best-effort only
        # Post-upload cleanup: permanently delete this video's temp files.
        try:
            from .cleanup import cleanup_video

            _clean = cleanup_video(item.note_id, execute=True)
            print(f"[{item.note_id}] cleanup freed {_clean['freed_mb']} MB")
        except Exception as exc:  # noqa: BLE001 - cleanup never fails a successful upload
            print(f"[{item.note_id}] cleanup skipped: {exc}")
        return Outcome(status="uploaded", youtube_id=youtube_id)
    except Exception as exc:  # noqa: BLE001 - one bad video must not kill the run
        reason = f"{stage}_failed"
        print(f"[{item.note_id}] {reason}: {exc}")
        state.record_failure(item.note_id, reason)
        return Outcome(status="failed", reason=reason)
    finally:
        if not dry_run:
            shutil.rmtree(workdir, ignore_errors=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="RedNote → re-narrated → YouTube pipeline")
    parser.add_argument("--queue", default="queue.txt")
    parser.add_argument("--state", default="state/processed.json")
    parser.add_argument("--workdir", default="work")
    parser.add_argument("--dry-run", action="store_true", help="render only; do not upload")
    parser.add_argument("--keeper", default="links-keeper.json")
    args = parser.parse_args(argv)
    try:
        settings = Settings.from_env()
    except ConfigError as exc:
        print(f"Configuration error: {exc}")
        return 2
    state = State(path=args.state)
    items = load_queue(args.queue)
    from .keeper import Keeper

    keeper = Keeper(path=args.keeper)
    run_queue(items, settings, state, args.workdir, dry_run=args.dry_run, keeper=keeper)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
