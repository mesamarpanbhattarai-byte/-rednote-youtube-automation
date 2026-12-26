from src.rewrite import Metadata
from src.upload import upload_video


class FakeRequest:
    def __init__(self, body):
        self.body = body

    def execute(self):
        return {"id": "dQw4w9WgXcQ"}


class FakeVideos:
    def __init__(self):
        self.body = None

    def insert(self, part, body, media_body=None):
        self.body = body
        return FakeRequest(body)


class FakeService:
    def __init__(self):
        self._videos = FakeVideos()

    def videos(self):
        return self._videos


class FakeResumableRequest:
    def __init__(self):
        self.calls = 0

    def next_chunk(self, num_retries=0):
        self.calls += 1
        if self.calls == 1:
            return None, None
        return None, {"id": "resumed123"}


class FakeResumableVideos:
    def __init__(self):
        self.req = FakeResumableRequest()

    def insert(self, part, body, media_body=None):
        return self.req


class FakeResumableService:
    def __init__(self):
        self._videos = FakeResumableVideos()

    def videos(self):
        return self._videos


def test_upload_resumable_retries_via_next_chunk(tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x" * 100)
    svc = FakeResumableService()
    md = Metadata(title="T", description="D", tags=[])
    vid = upload_video(video, md, service=svc)
    assert vid == "resumed123"
    assert svc.videos().req.calls >= 2


def test_upload_and_register_blocks_duplicate(tmp_path):
    import pytest

    from src.keeper import Keeper
    from src.upload import upload_and_register

    k = Keeper(path=tmp_path / "links-keeper.json")
    sp = tmp_path / "processed.json"
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    svc = FakeService()
    md = Metadata(title="T", description="D", tags=[])
    url = "http://xhslink.com/o/ASGUrFfnRI2"
    vid = upload_and_register(video, md, source_url=url, keeper=k, state_path=sp, service=svc)
    assert vid == "dQw4w9WgXcQ"
    assert k.is_blocked(url)
    # second attempt with same source must be blocked before any upload call
    with pytest.raises(RuntimeError, match="already"):
        upload_and_register(video, md, source_url=url, keeper=k, state_path=sp, service=svc)


def test_upload_is_public_and_returns_id(tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    svc = FakeService()
    md = Metadata(title="T", description="D", tags=["a", "b"])
    vid = upload_video(video, md, service=svc)
    assert vid == "dQw4w9WgXcQ"
    assert svc.videos().body["status"]["privacyStatus"] == "public"
    assert svc.videos().body["status"]["madeForKids"] is False
    # Official YouTube policy: realistic AI-altered content must be disclosed.
    assert svc.videos().body["status"]["containsSyntheticMedia"] is True
    assert svc.videos().body["snippet"]["title"] == "T"
    assert svc.videos().body["snippet"]["tags"] == ["a", "b"]
