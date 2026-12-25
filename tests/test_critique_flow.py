from pathlib import Path

from src import main
from src.config import Settings
from src.queue import QueueItem, State
from src.rewrite import Metadata, ScriptSegment
from src.transcribe import Segment


def test_critique_and_revision_happen_before_voice():
    seen = {}

    def synth(script, voice, out_dir):
        seen["script_text"] = script[0].english_text
        return Path("v.mp3")

    def upload(path, md, settings):
        seen["title"] = md.title
        return "vid"

    deps = main.Deps(
        download=lambda item, cookie, out_dir: Path(out_dir) / "in.mp4",
        transcribe=lambda video, model: [Segment(0, 4, "original transcript")],
        extract_frames=lambda video, out_dir: [],
        rewrite_script=lambda segs, frames, key: [ScriptSegment(0, 4, "draft line")],
        synthesize=synth,
        render=lambda video, narration, out, preset: Path(out),
        make_metadata=lambda script, key: Metadata(title="Draft title", description="d", tags=[]),
        upload=upload,
        archive=lambda *a, **k: None,
        preset_text="eq=contrast=1.05",
        critique_script=lambda script, segs, settings: [ScriptSegment(0, 4, "revised line")],
        critique_metadata=lambda md, script, settings: Metadata(title="Better title", description="d2", tags=[]),
    )
    settings = Settings(gemini_api_key="k", google_client_id="c", google_client_secret="s", google_refresh_token="r")
    tmp = Path("work/critique-flow-test")
    outcome = main.process_one(
        QueueItem(url="https://xhslink.com/aB3fXy", note_id="n1", raw_line="https://xhslink.com/aB3fXy"),
        settings,
        State(path=tmp / "p.json"),
        tmp / "w",
        deps=deps,
        dry_run=False,
    )
    assert outcome.status == "uploaded"
    assert seen["script_text"] == "revised line"
    assert seen["title"] == "Better title"
