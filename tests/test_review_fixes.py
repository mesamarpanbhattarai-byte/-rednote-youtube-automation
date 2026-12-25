import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from src import main
from src.config import Settings
from src.queue import QueueItem, State, canonical_id
from src.rewrite import Metadata, ScriptSegment, parse_script_json, rewrite_script
from src.transcribe import Segment
from src.voice import timeline_gaps


def test_xhslink_canonical_id_ignores_query():
    assert canonical_id("https://xhslink.com/aB3fXy?foo=1") == canonical_id("https://xhslink.com/aB3fXy")


def test_api_noteid_updates_item_note_id(tmp_path):
    import io

    from src.download import download_via_rednote_api

    def fake_opener(request, timeout=None):
        if "api/rednote" in request.full_url:
            return io.BytesIO(json.dumps({"status": True, "noteId": "realnote123", "downloads": [{"url": "https://cdn.example/v.mp4"}]}).encode())
        return io.BytesIO(b"data")

    item = QueueItem(url="https://xhslink.com/aB3fXy", note_id="hashid", raw_line="https://xhslink.com/aB3fXy")
    download_via_rednote_api(item, tmp_path, base_url="https://api.example", opener=fake_opener)
    assert item.note_id == "realnote123"


@pytest.mark.parametrize("payload", [
    [{"start": -1, "end": 2, "english_text": "x"}],
    [{"start": 2, "end": 2, "english_text": "x"}],
    [{"start": 0, "end": 5, "english_text": "a"}, {"start": 3, "end": 6, "english_text": "b"}],
    [{"start": 5, "end": 8, "english_text": "a"}, {"start": 0, "end": 2, "english_text": "b"}],
])
def test_parse_rejects_bad_timestamps(payload):
    with pytest.raises(Exception):
        parse_script_json(json.dumps(payload))


def test_parse_allows_gaps():
    out = parse_script_json(json.dumps([
        {"start": 0, "end": 2, "english_text": "a"},
        {"start": 5, "end": 7, "english_text": "b"},
    ]))
    assert len(out) == 2


def test_rewrite_repairs_malformed_json(monkeypatch):
    from src import rewrite as rw

    calls = {"n": 0}

    def fake(api_key, prompt, image_paths):
        calls["n"] += 1
        if calls["n"] == 1:
            return "garbage not json"
        return json.dumps([{"start": 0, "end": 4, "english_text": "Fixed."}])

    monkeypatch.setattr(rw, "_generate_text", fake)
    out = rewrite_script([Segment(0, 4, "你好")], frames=[], api_key="k")
    assert out[0].english_text == "Fixed."
    assert calls["n"] == 2


def test_timeline_gaps_include_leading_offset_and_gaps():
    script = [ScriptSegment(2, 5, "a"), ScriptSegment(7, 9, "b"), ScriptSegment(9, 10, "c")]
    assert timeline_gaps(script) == [2.0, 2.0, 0.0]


def _settings():
    return Settings(gemini_api_key="k", google_client_id="c", google_client_secret="s", google_refresh_token="r")


def _deps(tmp_path, download_map):
    def fake_download(item, cookie, out_dir):
        result = download_map[item.note_id]
        if isinstance(result, Exception):
            raise result
        p = Path(out_dir) / "in.mp4"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"in")
        return p

    def fake_render(video, narration, out, preset):
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_bytes(b"rendered")
        return Path(out)

    return main.Deps(
        download=fake_download,
        transcribe=lambda video, model: [Segment(0, 4, "你好")],
        extract_frames=lambda video, out_dir: [],
        rewrite_script=lambda segs, frames, key: [ScriptSegment(0, 4, "Hello")],
        synthesize=lambda script, voice, out_dir: Path("v.mp3"),
        render=fake_render,
        make_metadata=lambda script, key: Metadata(title="T", description="D", tags=[]),
        upload=lambda path, md, settings: "vid-" + Path(path).stem,
        archive=lambda path, cookie=None: None,
        preset_text="eq=contrast=1.05",
    )


def test_run_queue_failure_does_not_consume_slot(tmp_path):
    items = [
        QueueItem(url="https://xhslink.com/bad", note_id="bad", raw_line="https://xhslink.com/bad"),
        QueueItem(url="https://xhslink.com/good", note_id="good", raw_line="https://xhslink.com/good"),
    ]
    deps = _deps(tmp_path, {"bad": RuntimeError("captcha"), "good": Path("x")})
    state = State(path=tmp_path / "p.json")
    outcomes = main.run_queue(items, _settings(), state, tmp_path / "work", deps=deps, max_videos=1)
    assert [o.status for o in outcomes] == ["failed", "uploaded"]
    assert state.data["good"]["youtube_id"]


def test_process_one_writes_artifacts_for_terabox(tmp_path):
    item = QueueItem(url="https://xhslink.com/good", note_id="good", raw_line="https://xhslink.com/good")
    deps = _deps(tmp_path, {"good": Path("x")})
    outcome = main.process_one(item, _settings(), State(path=tmp_path / "p.json"), tmp_path / "work", deps=deps)
    assert outcome.status == "uploaded"
    assert (tmp_path / "artifacts" / "good.mp4").exists()
    meta = json.loads((tmp_path / "artifacts" / "good.json").read_text())
    assert meta["youtube_id"] == outcome.youtube_id
    assert meta["script"][0]["english_text"] == "Hello"


def test_workflow_commits_state_even_on_failure():
    yml = Path(".github/workflows/pipeline.yml").read_text()
    assert "if: always()" in yml
    assert "artifacts/" in yml
