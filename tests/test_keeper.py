import json

from src.keeper import Keeper

URL = "http://xhslink.com/o/ASGUrFfnRI2"


def test_provided_link_is_known_but_not_blocked(tmp_path):
    k = Keeper(path=tmp_path / "links-keeper.json")
    k.add_provided(URL)
    assert k.is_known(URL)
    assert not k.is_blocked(URL)


def test_verified_preview_blocks_repeat(tmp_path):
    k = Keeper(path=tmp_path / "links-keeper.json")
    k.add_provided(URL)
    k.mark_previewed(URL, title="Principal Day")
    assert not k.is_blocked(URL)
    k.mark_verified(URL)
    assert k.is_blocked(URL)


def test_uploaded_records_youtube_link_and_blocks(tmp_path):
    k = Keeper(path=tmp_path / "links-keeper.json")
    k.record_upload(URL, "whrseUhYgrE", title="Principal Day")
    entry = k.get(URL)
    assert entry["youtube_id"] == "whrseUhYgrE"
    assert entry["youtube_url"] == "https://www.youtube.com/watch?v=whrseUhYgrE"
    assert entry["status"] == "uploaded"
    assert k.is_blocked(URL)


def test_canonical_variants_are_same_link(tmp_path):
    k = Keeper(path=tmp_path / "links-keeper.json")
    k.add_provided(URL)
    assert k.is_known(URL + "?utm_source=share")
    assert not k.is_known("http://xhslink.com/o/OTHER123")


def test_mark_removed_blocks_and_keeps_history(tmp_path):
    k = Keeper(path=tmp_path / "links-keeper.json")
    k.record_upload(URL, "abc123", title="T")
    k.mark_removed(URL)
    e = k.get(URL)
    assert e["status"] == "removed"
    assert e["youtube_id"] == "abc123"  # history kept
    assert k.is_blocked(URL)


def test_mark_private_blocks_and_keeps_history(tmp_path):
    k = Keeper(path=tmp_path / "links-keeper.json")
    k.record_upload(URL, "abc123", title="T")
    k.mark_private(URL)
    e = k.get(URL)
    assert e["status"] == "private"
    assert e["youtube_id"] == "abc123"
    assert k.is_blocked(URL)


def test_youtube_id_duplicate_detected(tmp_path):
    k = Keeper(path=tmp_path / "links-keeper.json")
    k.record_upload(URL, "abc123", title="T")
    assert k.is_youtube_known("abc123")
    assert not k.is_youtube_known("different1")


def test_assert_upload_allowed_blocks_uploaded(tmp_path):
    import pytest

    k = Keeper(path=tmp_path / "links-keeper.json")
    k.record_upload(URL, "abc123")
    with pytest.raises(RuntimeError, match="already"):
        k.assert_upload_allowed(URL)


def test_record_everywhere_updates_keeper_and_state(tmp_path):
    kp = tmp_path / "links-keeper.json"
    sp = tmp_path / "processed.json"
    k = Keeper(path=kp)
    k.record_everywhere(URL, "xyz789", title="T", state_path=sp)
    assert k.is_blocked(URL)
    assert k.is_youtube_known("xyz789")
    import json as _j

    state = _j.loads(sp.read_text(encoding="utf-8"))
    assert any(v.get("youtube_id") == "xyz789" for v in state.values())


def test_save_load_roundtrip(tmp_path):
    p = tmp_path / "links-keeper.json"
    k = Keeper(path=p)
    k.record_upload(URL, "abc123", title="T")
    k2 = Keeper(path=p)
    assert k2.get(URL)["youtube_id"] == "abc123"
    data = json.loads(p.read_text(encoding="utf-8"))
    assert "links" in data
