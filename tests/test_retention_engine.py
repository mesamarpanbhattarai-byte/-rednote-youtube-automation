from src.retention_engine import apply_retention_fixes, learned_report, score_script
from src.rewrite import ScriptSegment


def _good():
    return [
        ScriptSegment(0, 4, "This channel makes $5,000 a month — and I want that money!"),
        ScriptSegment(4, 8, "So for 30 days I copied its exact style to steal those results."),
        ScriptSegment(8, 14, "Day one was building the channel from scratch in an hour."),
        ScriptSegment(14, 19, "But remember the money question — can a copied style really print $5,000?"),
        ScriptSegment(19, 22, "And that brings us right back to where we started: the money."),
    ]


def _weak():
    return [
        ScriptSegment(0, 20, "In this town there is a house near the school every day."),
        ScriptSegment(20, 40, "People walk around and do things in the street quietly."),
        ScriptSegment(40, 58, "Then something happens at the end of the story here."),
    ]


def test_strong_script_scores_high():
    r = score_script(_good())
    assert r["score"] >= 85
    assert r["issues"] == []


def test_weak_script_flagged():
    r = score_script(_weak())
    assert r["score"] < 70
    assert any("[HOOK]" in i for i in r["issues"])
    assert any("[COMEBACK]" in i or "[LOOP]" in i for i in r["issues"])


def test_fixes_add_hook_comeback_loop():
    fixed = apply_retention_fixes(_weak())
    r = score_script(fixed)
    assert r["score"] > score_script(_weak())["score"]
    assert "twist" in fixed[0].english_text
    assert "right back to where we started" in fixed[-1].english_text


def test_learned_report_reads_summaries(tmp_path):
    import json

    d = tmp_path / "jack-learn"
    d.mkdir()
    (d / "a.json").write_text(json.dumps(
        {"duration_s": 1800, "shots": 434, "cuts_per_min_avg": 14.6, "title": "T"}), encoding="utf-8")
    rep = learned_report(str(d))
    assert rep["videos"] == 1
    assert rep["avg_cuts_per_min"] == 14.6
