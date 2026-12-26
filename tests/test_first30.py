from src.first30 import apply_first30_fixes, simulate_first30
from src.rewrite import ScriptSegment


def _weak_script():
    return [
        ScriptSegment(0, 7, "In this town, I accidentally became the principal of my school for one day."),
        ScriptSegment(7, 10, "It began with a contest."),
        ScriptSegment(10, 13, "We pitched speeches to improve school."),
        ScriptSegment(13, 33, "Most suggested better lunches and longer recess and less homework every day in school."),
        ScriptSegment(33, 60, "Then everything changed completely."),
    ]


def _strong_script():
    return [
        ScriptSegment(0, 3, "I banned homework for a day — teachers freaked out!"),
        ScriptSegment(3, 6, "Double recess. Pizza for lunch. Pure chaos."),
        ScriptSegment(6, 12, "But by noon, everything started breaking."),
        ScriptSegment(12, 30, "Wait until you see what happened next."),
        ScriptSegment(30, 60, "The ending shocked everyone."),
    ]


def test_weak_hook_scroller_leaves_early():
    r = simulate_first30(_weak_script())
    scroller = next(p for p in r["personas"] if p["name"] == "casual_scroller")
    assert scroller["leave_at_s"] is not None and scroller["leave_at_s"] <= 10
    assert r["est_skip_rate_first30"] > 0.3
    assert any("hook" in f.lower() for f in r["fixes"])


def test_strong_hook_keeps_most_viewers():
    r = simulate_first30(_strong_script())
    assert r["est_skip_rate_first30"] < 0.35
    loyal = next(p for p in r["personas"] if p["name"] == "loyal_fan")
    assert loyal["watch_probability"] > 0.7


def test_pacing_flagged_when_too_many_words():
    script = [ScriptSegment(0, 3, "one two three four five six seven eight nine ten eleven twelve words here now")]
    r = simulate_first30(script)
    assert any("pacing" in f.lower() or "speed" in f.lower() for f in r["fixes"])


def test_apply_fixes_only_changes_first_30s(monkeypatch):
    import src.rewrite as rw

    def fake_generate(api_key, prompt, image_paths):
        heads = [
            {"start": 0, "end": 7, "english_text": "I became principal for ONE day — and broke the whole school!"},
            {"start": 7, "end": 10, "english_text": "It started with a contest."},
            {"start": 10, "end": 13, "english_text": "We pitched wild ideas to fix school."},
            {"start": 13, "end": 33, "english_text": "Most wanted better food, more recess, less homework."},
        ]
        import json as _j

        return _j.dumps(heads)

    monkeypatch.setattr(rw, "_generate_text", fake_generate)
    script = _weak_script()
    fixed = apply_first30_fixes(script, api_key="k")
    # tail (after 30s) untouched
    assert fixed[-1].english_text == script[-1].english_text
    # head revised, timing preserved
    assert fixed[0].start == script[0].start and fixed[0].end == script[0].end
    assert fixed[0].english_text != script[0].english_text


def test_apply_fixes_noop_when_already_strong(monkeypatch):
    script = _strong_script()
    called = {"n": 0}

    def counting_generate(api_key, prompt, image_paths):
        called["n"] += 1
        raise RuntimeError("should not be called for strong hook")

    import src.rewrite as rw

    monkeypatch.setattr(rw, "_generate_text", counting_generate)
    out = apply_first30_fixes(script, api_key="k")
    assert out[0].english_text == script[0].english_text
