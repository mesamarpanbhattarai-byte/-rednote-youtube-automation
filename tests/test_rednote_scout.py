import io
import json

from src.rednote_scout import items_to_candidates, run_actor


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_opener(script):
    """script: list of (url_substr, payload) consumed in order."""
    calls = []

    def opener(req, timeout=120):
        url = req.full_url
        calls.append(url)
        payload = script.pop(0)
        return Resp(json.dumps(payload).encode())

    opener.calls = calls
    return opener


def test_run_actor_polls_and_fetches_dataset():
    opener = fake_opener([
        {"data": {"id": "run1", "status": "RUNNING"}},
        {"data": {"id": "run1", "status": "SUCCEEDED", "defaultDatasetId": "ds1"}},
        [{"url": "https://www.xiaohongshu.com/discovery/item/abc", "title": "T", "noteId": "abc"}],
    ])
    items = run_actor(["roblox"], "tok", opener=opener, poll_s=0, max_polls=3)
    assert items[0]["noteId"] == "abc"
    assert "automation_studio~rednote-trend-forecaster" in opener.calls[0]
    assert "datasets/ds1/items" in opener.calls[-1]


def test_items_to_candidates_flexible_fields():
    items = [
        {"url": "http://xhslink.com/o/XYZ", "title": "One"},
        {"noteId": "66abc", "desc": "Two"},
        {"url": "http://xhslink.com/o/XYZ", "title": "dupe"},
        {"nothing": True},
        "not-a-dict",
    ]
    cands = items_to_candidates(items)
    assert len(cands) == 2
    assert cands[1]["url"].endswith("/66abc")
