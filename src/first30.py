"""First-30-seconds viewer simulation agent.

Simulates how different viewer types behave in the opening 30 seconds
(who stays, who leaves, when, and why), estimates the first-30s skip
rate, lists concrete fixes (hook, pacing, payoff, audience fit), and
applies those fixes to the opening segments only — timestamps and
everything after 30s stay untouched, so the video never breaks.
"""

import re

CURIOSITY_WORDS = {"why", "how", "secret", "mystery", "never", "finally", "suddenly", "what", "happens"}
PAYOFF_WORDS = {"banned", "chaos", "freaked", "broke", "shocking", "surprise", "panic", "secret", "mystery", "busted", "win", "free"}


def _words(text: str) -> list[str]:
    return [w for w in text.replace("—", " ").split() if w.strip()]


def hook_score(script) -> int:
    if not script:
        return 0
    first = script[0].english_text
    first_words = _words(first)
    head_text = " ".join(s.english_text for s in script if s.start < 30).lower()
    score = 40
    if any(w in head_text for w in CURIOSITY_WORDS):
        score += 15
    if any(w in head_text for w in PAYOFF_WORDS):
        score += 10
    if "!" in first or any(ch.isdigit() for ch in first):
        score += 10
    # Jack Craig money/stakes pattern: $ amounts, %, millions, earnings
    if re.search(r"(\$|€|%|million|billion|thousand|earn|revenue|profit)", first, re.I):
        score += 10
    if len(first_words) > 12:
        score -= 10
    if len(first_words) < 4:
        score -= 5
    return max(0, min(100, score))


def _persona(name, hook, threshold, early_leave, mid_leave):
    if hook >= threshold + 25:
        return {"name": name, "watch_probability": 0.95, "leave_at_s": None, "reason": "hook holds attention past 30s"}
    if hook >= threshold:
        return {"name": name, "watch_probability": 0.8, "leave_at_s": None, "reason": "hook is good enough to keep watching"}
    if hook >= threshold - 20:
        return {"name": name, "watch_probability": round(0.3 + (hook / max(1, threshold)) * 0.3, 2), "leave_at_s": mid_leave, "reason": "curiosity fades before the payoff lands"}
    return {"name": name, "watch_probability": 0.15, "leave_at_s": early_leave, "reason": "weak hook - loses patience in the first seconds"}


def simulate_first30(script) -> dict:
    script = list(script or [])
    head = [s for s in script if s.start < 30]
    head_words = sum(len(_words(s.english_text)) for s in head)
    span = max(1.0, min(30.0, float(head[-1].end) if head else 30.0))
    wps = head_words / span if span else 0.0
    hook = hook_score(script)
    personas = [
        _persona("curious_kid", hook, threshold=45, early_leave=7, mid_leave=15),
        _persona("casual_scroller", hook, threshold=70, early_leave=5, mid_leave=12),
        _persona("loyal_fan", hook, threshold=30, early_leave=10, mid_leave=20),
        _persona("parent_audience", hook, threshold=40, early_leave=10, mid_leave=18),
    ]
    mean_watch = sum(p["watch_probability"] for p in personas) / len(personas) if personas else 0.0
    fixes: list[str] = []
    head_lower = " ".join(s.english_text for s in head).lower()
    if hook < 60:
        fixes.append("[HOOK] Rewrite the first line as a high-stakes tease (max 10 words): put the biggest payoff and a curiosity gap in line one.")
    if not any(w in head_lower for w in PAYOFF_WORDS):
        fixes.append("[HOOK] No payoff/surprise word in the first 30s - move the biggest payoff tease into line one.")
    if not any(w in head_lower for w in CURIOSITY_WORDS):
        fixes.append("[HOOK] No curiosity gap - end the first line with an open loop (e.g. '...and then everything broke.').")
    if wps > 3.2:
        fixes.append(f"[PACING] First 30s speaks at {wps:.1f} words/sec - too fast to follow; cut words per line to the duration budgets.")
    if head and wps < 1.2:
        fixes.append(f"[PACING] First 30s is too slow/empty ({wps:.1f} words/sec) - tighten pauses and pull the payoff earlier.")
    return {
        "hook_score": hook,
        "est_skip_rate_first30": round(1.0 - mean_watch, 2),
        "personas": personas,
        "fixes": fixes,
        "words_first30": head_words,
        "wps_first30": round(wps, 2),
    }


def apply_first30_fixes(script, api_key: str | None = None, settings=None):
    """Revise only segments starting before 30s; tail and all timings untouched.

    Returns the original script unchanged when the hook is already strong
    or when every revision provider fails (never break the video).
    """
    script = list(script or [])
    if not script:
        return script
    report_sim = simulate_first30(script)
    if report_sim["hook_score"] >= 60:
        return script
    head = [s for s in script if s.start < 30]
    tail = [s for s in script if s.start >= 30]
    if not head:
        return script
    report = {"all_bad": report_sim["fixes"], "all_fix": report_sim["fixes"]}
    key = api_key if api_key is not None else (getattr(settings, "gemini_api_key", "") if settings else "")
    try:
        from .rewrite import revise_script_with_critique

        revised_head = revise_script_with_critique(head, report, key)
    except Exception as exc:  # noqa: BLE001 - fixes are best-effort, original stays valid
        print(f"first30 fixes skipped ({exc}); keeping original opening")
        return script
    return list(revised_head) + list(tail)
