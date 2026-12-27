from src.shorts_gate import evaluate


def test_short_vertical_ok():
    ok, _ = evaluate(120, 720, 1280, allow_long=False)
    assert ok


def test_too_long_blocked():
    ok, reason = evaluate(216, 720, 1280, allow_long=False)
    assert not ok and "216s" in reason


def test_landscape_blocked():
    ok, reason = evaluate(60, 1280, 720, allow_long=False)
    assert not ok and "vertical" in reason


def test_allow_long_overrides():
    ok, _ = evaluate(216, 720, 1280, allow_long=True)
    assert ok


def test_ch2_ranking_long_exempt():
    assert evaluate(600, 720, 1280, allow_long=False, channel="ch2")[0]
    assert not evaluate(600, 1280, 720, allow_long=False, channel="ch2")[0]  # still vertical


def test_boundary_179():
    assert evaluate(179, 720, 1280, allow_long=False)[0]
    assert not evaluate(180, 720, 1280, allow_long=False)[0]
