import subprocess
from pathlib import Path

import src.voice as voice
from src.rewrite import ScriptSegment


def test_fish_failure_falls_back_to_edge_tts(tmp_path, monkeypatch):
    monkeypatch.setenv("FISH_API_KEY", "fish_test")
    monkeypatch.setenv("FISH_VOICE_ID", "some-voice")
    monkeypatch.delenv("TTS_PITCH_FACTOR", raising=False)
    monkeypatch.delenv("TTS_SPEED_FACTOR", raising=False)
    monkeypatch.delenv("CLEANVOICE_API_KEY", raising=False)
    monkeypatch.delenv("FISH_MODEL", raising=False)

    def boom(*a, **k):
        raise RuntimeError("402 insufficient credit")

    monkeypatch.setattr(voice, "_fetch_fish_mp3", boom)
    monkeypatch.setattr(voice, "_has_rubberband", lambda: False)

    used = {}

    class FakeCommunicate:
        def __init__(self, text, voice_name):
            used["text"] = text

        async def save(self, dest):
            Path(dest).write_bytes(b"fake-mp3")

    import edge_tts

    monkeypatch.setattr(edge_tts, "Communicate", FakeCommunicate)
    monkeypatch.setattr(voice, "_probe_duration", lambda p: 1.0)

    def fake_run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(voice.subprocess, "run", fake_run)

    out = voice.synthesize([ScriptSegment(0, 4, "Hello fallback")], "en-US-ChristopherNeural", tmp_path)
    assert out.name == "voiceover.mp3"
    assert used["text"] == "Hello fallback"
