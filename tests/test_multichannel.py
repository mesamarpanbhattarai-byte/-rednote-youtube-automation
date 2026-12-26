import json

import pytest

from src.config import Settings
from src.keeper import Keeper
from src.queue import load_queue


def test_queue_channel_prefix(tmp_path):
    q = tmp_path / "queue.txt"
    q.write_text(
        "http://xhslink.com/o/PLAIN1\nch2: http://xhslink.com/o/CHAN2X\n[roblox] http://xhslink.com/o/CHAN3X\n",
        encoding="utf-8",
    )
    items = load_queue(q)
    # Brackets mean style now ([roblox]); channels use chN: prefix.
    assert [i.channel for i in items] == ["main", "ch2", "main"]
    assert [i.style for i in items] == ["other", "other", "roblox"]
    assert items[1].url == "http://xhslink.com/o/CHAN2X"


def test_keeper_channel_field_and_cross_channel_block(tmp_path):
    k = Keeper(path=tmp_path / "links-keeper.json")
    k.record_upload("http://xhslink.com/o/AAAAAA1", "vid001", title="T", channel="ch2")
    e = k.get("http://xhslink.com/o/AAAAAA1")
    assert e["channel"] == "ch2"
    # same source link is blocked everywhere, including for main
    assert k.is_blocked("http://xhslink.com/o/AAAAAA1")
    data = json.loads((tmp_path / "links-keeper.json").read_text(encoding="utf-8"))
    assert data["links"][e["note_id"]]["channel"] == "ch2"


def test_keeper_old_entries_default_main_channel(tmp_path):
    from src.queue import canonical_id

    url = "http://xhslink.com/o/OLD1"
    key = canonical_id(url)
    p = tmp_path / "links-keeper.json"
    p.write_text(json.dumps({"links": {key: {"source_url": url, "note_id": key, "status": "uploaded", "youtube_id": "old1"}}}), encoding="utf-8")
    k = Keeper(path=p)
    assert k.get("http://xhslink.com/o/OLD1")["channel"] == "main"


def test_settings_for_channel_resolution():
    from src.config import settings_for_channel

    base = Settings(
        gemini_api_key="g",
        google_client_id="main-id",
        google_client_secret="main-secret",
        google_refresh_token="main-refresh",
    )
    env = {
        "GOOGLE_CLIENT_ID_CH2": "ch2-id",
        "GOOGLE_CLIENT_SECRET_CH2": "ch2-secret",
        "GOOGLE_REFRESH_TOKEN_CH2": "ch2-refresh",
    }
    ch2 = settings_for_channel(base, "ch2", env)
    assert ch2.google_refresh_token == "ch2-refresh"
    assert ch2.google_client_id == "ch2-id"
    # main falls back to the original secrets
    main = settings_for_channel(base, "main", env)
    assert main.google_refresh_token == "main-refresh"
    # unchanged base fields carry over (shared AI providers)
    assert ch2.gemini_api_key == "g"


def test_settings_for_unconfigured_channel_raises():
    from src.config import ChannelNotConfigured, settings_for_channel

    base = Settings(gemini_api_key="g", google_client_id="a", google_client_secret="b", google_refresh_token="c")
    with pytest.raises(ChannelNotConfigured):
        settings_for_channel(base, "ch9", {})
