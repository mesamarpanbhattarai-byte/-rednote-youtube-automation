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
