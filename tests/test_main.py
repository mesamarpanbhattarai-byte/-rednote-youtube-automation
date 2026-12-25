from pathlib import Path

from src import main
from src.config import Settings
from src.queue import QueueItem, State
from src.rewrite import Metadata, ScriptSegment
from src.transcribe import Segment


def _settings():
    return Settings(gemini_api_key="k", google_client_id="c", google_client_secret="s", google_refresh_token="r")


def _item():
    return QueueItem(url="https://xhslink.com/aB3fXy", note_id="n1", raw_line="https://xhslink.com/aB3fXy")


def test_process_one_happy_path_persists_youtube_id_before_archive(tmp_path):
    order = []
    state = State(path=tmp_path / "processed.json")

    def fake_archive(path, cookie=None):
        order.append(("archive", state.data.get("n1", {}).get("youtube_id")))
        from src.archive import ArchiveResult

        return ArchiveResult(ok=False, detail="manual")

    deps = main.Deps(
        download=lambda item, cookie, out_dir: (order.append("download"), Path(out_dir) / "in.mp4")[1],
        transcribe=lambda video, model: [Segment(0, 4, "你好")],
        extract_frames=lambda video, out_dir: [],
        rewrite_script=lambda segs, frames, key: [ScriptSegment(0, 4, "Hello")],
        synthesize=lambda script, voice, out_dir: Path(out_dir) / "voice.mp3",
        render=lambda video, narration, out, preset: Path(out),
        make_metadata=lambda script, key: Metadata(title="T", description="D", tags=[]),
        upload=lambda path, md, settings: (order.append("upload"), sleep_persist(state), "vid123")[2],
        archive=fake_archive,
        preset_text="eq=contrast=1.05",
    )
    # simulate: upload must persist id immediately (main does it right after upload returns)
    def sleep_persist(st):
        return None

    outcome = main.process_one(_item(), _settings(), state, tmp_path / "work", deps=deps)
    assert outcome.status == "uploaded"
    assert outcome.youtube_id == "vid123"
    # archive ran after state already had the youtube_id
    assert ("archive", "vid123") in order
    assert State(path=tmp_path / "processed.json").data["n1"]["youtube_id"] == "vid123"


def test_process_one_no_speech_never_uploads(tmp_path):
    uploaded = []
    deps = main.Deps(
        download=lambda item, cookie, out_dir: Path(out_dir) / "in.mp4",
        transcribe=lambda video, model: [],
        extract_frames=lambda video, out_dir: [],
        rewrite_script=lambda *a, **k: [],
        synthesize=lambda *a, **k: Path("v.mp3"),
        render=lambda *a, **k: Path("o.mp4"),
        make_metadata=lambda *a, **k: Metadata("T", "D", []),
        upload=lambda *a, **k: uploaded.append(1) or "x",
        archive=lambda *a, **k: None,
        preset_text="eq=contrast=1.05",
    )
    outcome = main.process_one(_item(), _settings(), State(path=tmp_path / "p.json"), tmp_path / "w", deps=deps)
    assert outcome.status == "failed" and outcome.reason == "no_speech"
    assert uploaded == []
