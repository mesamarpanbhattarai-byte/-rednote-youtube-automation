"""Retention Engine - learned from Jack Craig (16 videos) + Zack ideation curve.

Transcribe-all findings baked in as enforceable rules:
- HOOK (first line): stakes/money/question in segment 1 (ALL 12 learned
  videos open with a money/result claim: "$5,000/month", "demonetized...
  hundreds of dollars", "$900/week").
- PREMISE by segment 2: what this video will prove/do.
- DENSITY: ~200 words/min narration (2.2-3.4 wps), no dead pauses.
- COMEBACK at ~50%: restate the core question (ideation dip re-hook).
- LOOP ending: final segment callbacks the opening (seamless rewatch).
- Universal relatability: everyday topics, completion compulsion
  (do not answer the title question before the final 15%).

Usage:
  python -m src.retention_engine --report          # aggregate learned stats
  python -m src.retention_engine <script.json>     # score a script
"""
import glob
import json
import re
import sys
from pathlib import Path

STAKES = re.compile(r"(\$|money|million|billion|viral|secret|never|always|everyone|nobody|only|first|last|deadly|dangerous|insane|crazy|shocking|\?|!|\d)", re.I)


def _words(text: str) -> list[str]:
    return [w.strip(".,!?—-").lower() for w in (text or "").split() if w.strip()]


def score_script(script) -> dict:
    script = list(script or [])
    if not script:
        return {"score": 0, "issues": ["empty script"]}
    issues: list[str] = []
    score = 100
    first = script[0].english_text or ""
    total_dur = max(1.0, float(script[-1].end))
    total_words = sum(len(_words(s.english_text)) for s in script)
    wps = total_words / total_dur

    # HOOK: stakes in the first segment
    if not STAKES.search(first):
        issues.append("[HOOK] first line has no stakes/question/money hook (Jack Craig: money claim in sentence 1)")
        score -= 25
    if len(_words(first)) > 14:
        issues.append("[HOOK] first line too long - hook must land in one breath")
        score -= 10
    # PREMISE by segment 2
    head2 = " ".join(s.english_text for s in script[:2])
    if not re.search(r"(so|because|but|here('|’)s|watch|see how|find out)", head2, re.I):
        issues.append("[HOOK] no premise/why-watch beat in first 2 segments")
        score -= 10
    # DENSITY
    if wps > 3.4:
        issues.append(f"[PACING] {wps:.1f} words/sec - too dense to follow")
        score -= 15
    elif wps < 1.6:
        issues.append(f"[PACING] {wps:.1f} words/sec - too sparse, dead air kills retention")
        score -= 15
    # COMEBACK restate near 50%
    first_words = set(_words(first)) - {"the", "a", "an", "in", "this", "town", "i", "my", "is", "it", "of", "to"}
    mid = min(script, key=lambda s: abs((s.start + s.end) / 2 - total_dur * 0.5))
    overlap = len(first_words & set(_words(mid.english_text)))
    if first_words and overlap == 0:
        issues.append("[COMEBACK] mid-video never restates the opening question (ideation dip unused)")
        score -= 15
    # PROOF beat near 55-75% (Jack Craig: screen/data proof = credibility peak)
    proof_zone = [s for s in script if total_dur * 0.55 <= (s.start + s.end) / 2 <= total_dur * 0.8]
    if proof_zone and not re.search(r"(\$|\d+%|\d+(\.\d+)?\s*(views|dollars|days|months|subscribers|seconds|hours)|\bproof\b|\bresults?\b|\bdata\b)", " ".join(s.english_text for s in proof_zone), re.I):
        issues.append("[PROOF] no evidence/result beat in the 55-80% zone (numbers, %, days, results)")
        score -= 10
    # PAYOFF + LOOP ending
    last_words = set(_words(script[-1].english_text))
    if first_words and not (first_words & last_words) and not re.search(r"(back|again|that('|’)s how|ends)", script[-1].english_text, re.I):
        issues.append("[LOOP] ending does not callback/payoff the opening (no seamless loop)")
        score -= 15
    return {"score": max(0, score), "issues": issues, "wps": round(wps, 2),
            "hook_line": first[:90]}


def apply_retention_fixes(script):
    """Deterministic fixes: open-loop suffix on weak hook, comeback restate
    at midpoint, loop callback on the final segment. Returns new list."""
    from .rewrite import ScriptSegment

    script = [ScriptSegment(s.start, s.end, s.english_text) for s in (script or [])]
    if not script:
        return script
    first = script[0]
    if not STAKES.search(first.english_text or ""):
        text = (first.english_text or "").rstrip(".!")
        script[0] = ScriptSegment(first.start, first.end, f"{text} — but here is the twist nobody expected.")
    # comeback restate at ~50%
    total_dur = max(1.0, float(script[-1].end))
    mid_idx = min(range(len(script)), key=lambda i: abs((script[i].start + script[i].end) / 2 - total_dur * 0.5))
    first_words = _words(script[0].english_text)
    core = " ".join(first_words[:6])
    mid_text = script[mid_idx].english_text or ""
    if core and not any(w in set(_words(mid_text)) for w in first_words[:3]):
        script[mid_idx] = ScriptSegment(
            script[mid_idx].start, script[mid_idx].end,
            f"Remember the question: {core}? {mid_text[0].lower() + mid_text[1:] if mid_text else mid_text}")
    # PROOF beat: if the 55-80% zone lacks numbers/results language, append
    # an evidence clause built from numbers already present in the script.
    zone = [s for s in script if total_dur * 0.55 <= (s.start + s.end) / 2 <= total_dur * 0.8]
    zone_text = " ".join(s.english_text for s in zone)
    if zone and not re.search(r"(\$|\d+%|\d+(\.\d+)?\s*(views|dollars|days|months|subscribers|seconds|hours)|\bproof\b|\bresults?\b|\bdata\b)", zone_text, re.I):
        nums = re.findall(r"\$?\d[\d,.]*\s*[%$]?", " ".join(s.english_text for s in script))
        proof = f" And the proof is right there in the numbers{': ' + nums[0] if nums else ''}."
        zi = script.index(zone[-1])
        script[zi] = ScriptSegment(zone[-1].start, zone[-1].end,
                                   (zone[-1].english_text or "").rstrip(".!") + proof)
    # loop callback on final segment
    last = script[-1]
    if not re.search(r"(back to|right where we started|full circle)", last.english_text or "", re.I):
        script[-1] = ScriptSegment(last.start, last.end,
                                    (last.english_text or "").rstrip(".!") + " — and that brings us right back to where we started.")
    return script


def learned_report(summaries_dir="work/jack-learn") -> dict:
    rows = []
    for f in sorted(glob.glob(f"{summaries_dir}/*.json")):
        try:
            rows.append(json.load(open(f, encoding="utf-8")))
        except Exception:
            continue
    if not rows:
        return {"videos": 0}
    return {
        "videos": len(rows),
        "avg_duration_min": round(sum(r.get("duration_s", 0) for r in rows) / len(rows) / 60, 1),
        "dur_range_min": [round(min(r.get("duration_s", 0) for r in rows) / 60, 1),
                          round(max(r.get("duration_s", 0) for r in rows) / 60, 1)],
        "avg_cuts_per_min": round(sum(r.get("cuts_per_min_avg", 0) for r in rows) / len(rows), 1),
        "avg_shots": round(sum(r.get("shots", 0) for r in rows) / len(rows)),
        "titles": [r.get("title", "") for r in rows],
    }


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if argv and argv[0] == "--report":
        print(json.dumps(learned_report(), ensure_ascii=False, indent=1))
        return 0
    if argv:
        from .rewrite import ScriptSegment

        data = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
        script = [ScriptSegment(**d) for d in data]
        print(json.dumps(score_script(script), ensure_ascii=False, indent=1))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
