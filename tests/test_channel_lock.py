from src.channel_lock import evaluate


def test_roblox_main_ok():
    assert evaluate("roblox", "main", allow=False)[0]


def test_girls_blocked():
    ok, reason = evaluate("girls", "main", allow=False)
    assert not ok and "roblox" in reason


def test_other_channel_blocked():
    assert not evaluate("roblox", "ch2", allow=False)[0]


def test_allow_override():
    assert evaluate("girls", "main", allow=True)[0]
