import json

from src.queue import State, canonical_id, extract_url, load_queue


def test_extract_url_from_share_text():
    line = "Title here https://xhslink.com/aB3fXy please watch"
    assert extract_url(line) == "https://xhslink.com/aB3fXy"


def test_extract_url_none_when_no_url():
    assert extract_url("no link here") is None


def test_canonical_id_full_url():
    url = "https://www.xiaohongshu.com/explore/65f1abc2345678def0"
    assert canonical_id(url) == "65f1abc2345678def0"


def test_canonical_id_discovery_url():
    url = "https://www.xiaohongshu.com/discovery/item/65f1abc2345678def0?source=web"
    assert canonical_id(url) == "65f1abc2345678def0"


def test_canonical_id_short_link_fallback_is_stable():
    url = "https://xhslink.com/aB3fXy"
    assert canonical_id(url) == canonical_id(url)
    assert canonical_id(url) != canonical_id("https://xhslink.com/other1")


def test_load_queue_skips_comments_and_blanks(tmp_path):
    q = tmp_path / "queue.txt"
    q.write_text("# comment\n\nhttps://xhslink.com/aB3fXy\nshare text https://www.xiaohongshu.com/explore/65f1abc2345678def0 now\n", encoding="utf-8")
    items = load_queue(q)
    assert [i.note_id for i in items] == [canonical_id("https://xhslink.com/aB3fXy"), "65f1abc2345678def0"]
    assert items[1].url == "https://www.xiaohongshu.com/explore/65f1abc2345678def0"


def test_state_retry_limit(tmp_path):
    s = State(path=tmp_path / "processed.json")
    for _ in range(3):
        s.record_failure("n1", "download_failed")
    assert s.is_done("n1")
    assert not s.should_retry("n1")


def test_state_should_retry_before_limit(tmp_path):
    s = State(path=tmp_path / "processed.json")
    s.record_failure("n1", "download_failed")
    assert s.should_retry("n1")
    assert not s.is_done("n1")


def test_state_persists_youtube_id(tmp_path):
    p = tmp_path / "processed.json"
    s = State(path=p)
    s.record_success("n1", "dQw4w9WgXcQ")
    s.save()
    data = json.loads(p.read_text(encoding="utf-8"))
    assert data["n1"]["youtube_id"] == "dQw4w9WgXcQ"
    assert State(path=p).is_done("n1")
