from src.rewrite import ScriptSegment
from src.voice import fit_plan


def test_fit_exact_length():
    d = fit_plan([ScriptSegment(0, 10, "x")], [10.0])[0]
    assert d.atempo_factor == 1.0 and d.pad_seconds == 0 and d.trim_seconds == 0


def test_fit_too_long_speeds_up_instead_of_trimming():
    d = fit_plan([ScriptSegment(0, 10, "x")], [13.0])[0]
    assert d.atempo_factor == 1.3
    assert d.trim_seconds == 0  # never cut speech: speed up instead


def test_fit_too_short_pads():
    d = fit_plan([ScriptSegment(0, 10, "x")], [8.0])[0]
    assert d.pad_seconds == 2.0


def test_fit_uses_following_gap_before_speeding_up():
    # Segment window is 0-10s, next segment starts at 20s: 15s of speech fits
    # into the gap at natural speed, with no trim and no speed-up needed.
    segs = [ScriptSegment(0, 10, "x"), ScriptSegment(20, 30, "y")]
    d = fit_plan(segs, [15.0, 5.0])[0]
    assert d.atempo_factor == 1.0
    assert d.trim_seconds == 0
    assert d.fit_target == 20.0


def test_fit_factor_never_outside_bounds():
    for dur in (1.0, 5.0, 20.0, 100.0):
        d = fit_plan([ScriptSegment(0, 10, "x")], [dur])[0]
        assert 0.85 <= d.atempo_factor <= 1.5
