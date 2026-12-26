import io
from pathlib import Path

import src.voice as voice


class FakeAudioDownload:
    def __init__(self, dest_content=b"cleaned"):
        self.content = dest_content
        self.downloaded_to = None

    def download(self, dest):
        self.downloaded_to = dest
        Path(dest).write_bytes(self.content)


class FakeAudioUrl:
    url = "https://cdn.example/cleaned.mp3"


class FakeResult:
    def __init__(self, audio):
        self.audio = audio


class FakeClient:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def process(self, path, **kwargs):
        self.calls.append((path, kwargs))
        return self.result


def test_refine_with_download_style_result(tmp_path):
    src = tmp_path / "voiceover.mp3"
    src.write_bytes(b"raw")
    client = FakeClient(FakeResult(FakeAudioDownload()))
    out = voice.refine_with_cleanvoice(src, api_key="cvk_test", client=client)
    assert out.exists() and out.read_bytes() == b"cleaned"
    assert out.name == "voiceover-cleaned.mp3"
    path, kwargs = client.calls[0]
    assert kwargs.get("studio_sound") is True
    assert kwargs.get("normalize") is True
    assert kwargs.get("remove_noise") is True
    # timing-affecting cuts must NOT be enabled (would desync from video)
    assert not kwargs.get("fillers")
    assert not kwargs.get("long_silences")


def test_refine_with_url_style_result(tmp_path):
    src = tmp_path / "voiceover.mp3"
    src.write_bytes(b"raw")

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_opener(req, timeout=None):
        return Resp(b"from-url")

    client = FakeClient(FakeResult(FakeAudioUrl()))
    out = voice.refine_with_cleanvoice(src, api_key="k", client=client, opener=fake_opener)
    assert out.read_bytes() == b"from-url"


def test_maybe_refine_no_key_returns_original(tmp_path, monkeypatch):
    monkeypatch.delenv("CLEANVOICE_API_KEY", raising=False)
    p = tmp_path / "voiceover.mp3"
    p.write_bytes(b"raw")
    assert voice.maybe_refine_voiceover(p, api_key=None) == p


def test_maybe_refine_failure_returns_original(tmp_path, monkeypatch):
    monkeypatch.setenv("CLEANVOICE_API_KEY", "cvk_test")
    p = tmp_path / "voiceover.mp3"
    p.write_bytes(b"raw")

    class Boom:
        def process(self, *a, **k):
            raise RuntimeError("api down")

    monkeypatch.setattr(voice, "_make_cleanvoice_client", lambda key: Boom())
    assert voice.maybe_refine_voiceover(p) == p
