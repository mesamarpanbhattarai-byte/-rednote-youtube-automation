from src.autosource import enqueue_candidates, filter_candidates, search_candidates
from src.keeper import Keeper
from src.queue_room import QueueRoom


class FakeSearch:
    def list(self, **kw):
        class R:
            def execute(self_inner):
                return {"items": [
                    {"id": {"videoId": "abcdefghijk"}, "snippet": {"title": "In This Town Roblox Story"}},
                    {"id": {"videoId": "lmnopqrstuv"}, "snippet": {"title": "Too long video"}},
                    {"id": {"videoId": "wxyz1234567"}, "snippet": {"title": "Already queued one"}},
                ]}
        return R()


class FakeVideos:
    def list(self, **kw):
        durations = {"abcdefghijk": "PT2M", "lmnopqrstuv": "PT9M", "wxyz1234567": "PT1M30S"}

        class R:
            def execute(self_inner):
                return {"items": [{"id": vid, "contentDetails": {"duration": d}} for vid, d in durations.items()]}
        return R()


class FakeService:
    def search(self):
        return FakeSearch()

    def videos(self):
        return FakeVideos()


def test_search_candidates_dedupes():
    cands = search_candidates(FakeService(), queries=["a", "b"])
    assert [c["video_id"] for c in cands] == ["abcdefghijk", "lmnopqrstuv", "wxyz1234567"]
    assert cands[0]["note_id"] == "yt_abcdefghijk"


def test_filter_drops_long_and_known(tmp_path):
    keeper = Keeper(path=tmp_path / "k.json")
    keeper.add_provided("https://www.youtube.com/watch?v=wxyz1234567", style="roblox")
    room = QueueRoom(path=tmp_path / "qr.json")
    cands = search_candidates(FakeService(), queries=["a"])
    kept = filter_candidates(FakeService(), cands, keeper=keeper, room=room)
    assert [c["video_id"] for c in kept] == ["abcdefghijk"]  # 9min dropped, known dropped


def test_enqueue_writes_queue_and_room(tmp_path):
    keeper = Keeper(path=tmp_path / "k.json")
    room = QueueRoom(path=tmp_path / "qr.json")
    qtxt = tmp_path / "queue.txt"
    qtxt.write_text("", encoding="utf-8")
    cands = [{"video_id": "abcdefghijk", "title": "Roblox story in this town", "url": "http://xhslink.com/o/AbC123xYz9",
              "note_id": "yt_abcdefghijk", "duration_s": 120}]
    queued = enqueue_candidates(cands, keeper, room, queue_txt=str(qtxt))
    assert len(queued) == 1
    assert "xhslink.com/o/AbC123xYz9" in qtxt.read_text(encoding="utf-8")
    assert room.get("yt_abcdefghijk").room == "inbox"
    assert keeper.is_known("http://xhslink.com/o/AbC123xYz9")


def test_youtube_source_refused_without_allow(tmp_path, monkeypatch):
    monkeypatch.delenv("ALLOW_YOUTUBE_SOURCE", raising=False)
    keeper = Keeper(path=tmp_path / "k.json")
    room = QueueRoom(path=tmp_path / "qr.json")
    qtxt = tmp_path / "queue.txt"
    qtxt.write_text("", encoding="utf-8")
    cands = [{"video_id": "abcdefghijk", "title": "T", "url": "https://www.youtube.com/watch?v=abcdefghijk",
              "note_id": "yt_abcdefghijk", "duration_s": 120}]
    queued = enqueue_candidates(cands, keeper, room, queue_txt=str(qtxt))
    assert queued == []  # RedNote-only rule: YouTube sources refused by default
