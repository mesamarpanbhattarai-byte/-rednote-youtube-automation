from src.captions import build_ass
from src.rewrite import ScriptSegment


def test_ass_has_events_and_style():
    script = [ScriptSegment(0.0, 3.8, "Secret: I'm the ONLY human here!"),
              ScriptSegment(3.8, 6.5, "They would expose me town-wide.")]
    ass = build_ass(script)
    assert "[Events]" in ass and "PlayResX: 2160" in ass
    assert "0:00:00.00,0:00:03.80" in ass
    assert "ONLY human" in ass
    assert ass.count("Dialogue:") == 2
