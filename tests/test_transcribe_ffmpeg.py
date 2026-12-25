import subprocess

import numpy as np

import src.transcribe as tr


class FakeSeg:
    start, end, text = 0.0, 2.0, "你好"


class FakeModel:
    def __init__(self, *a, **k):
        self.seen = None

    def transcribe(self, audio, vad_filter=True):
        self.seen = audio
        return [FakeSeg()], None


def test_transcribe_feeds_ffmpeg_waveform_to_model(tmp_path, monkeypatch):
    captured = {}

    def fake_run(cmd, **kw):
        captured["cmd"] = cmd
        return subprocess.CompletedProcess(cmd, 0, stdout=np.zeros(16000, dtype=np.float32).tobytes(), stderr="")

    monkeypatch.setattr(tr.subprocess, "run", fake_run)
    model = FakeModel()
    monkeypatch.setattr(tr, "_load_model", lambda name: model)
    out = tr.transcribe(tmp_path / "v.mp4", "base")
    assert out[0].text == "你好"
    assert isinstance(model.seen, np.ndarray)
    assert any("f32le" in c for c in captured["cmd"])
