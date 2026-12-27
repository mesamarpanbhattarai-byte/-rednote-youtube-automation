from src.channel_lock import evaluate, format_for


def test_main_roblox_ok():
    assert evaluate("roblox", "main", allow=False)[0]


def test_main_girls_blocked():
    ok, reason = evaluate("girls", "main", allow=False)
    assert not ok and "roblox" in reason


def test_ch2_funny_ranking_ok():
    assert evaluate("funny", "ch2", allow=False)[0]
    assert format_for("ch2") == "ranking_long"


def test_ch2_roblox_blocked():
    assert not evaluate("roblox", "ch2", allow=False)[0]


def test_unknown_channel_blocked():
    assert not evaluate("roblox", "ch9", allow=False)[0]


def test_allow_override():
    assert evaluate("girls", "main", allow=True)[0]
    assert evaluate("roblox", "ch2", allow=True)[0]
