"""Video identifier + channel router.

Reads a transcript/title, scores category keywords, and routes the video
to its locked channel:
  - roblox (incl. roblox horror)  -> main / roblox  (SB_Robloxy Shorts)
  - funny fails / ranking / SFX   -> ch2 / funny    (Sound Goofy ranking)
  - anything else                 -> unrouted (needs the user's decision)

Usage:
  python -m src.classifier "transcript text ..."
  python -m src.classifier --transcript work/<note>/transcript.json
"""

CATEGORIES = {
    "roblox": ["roblox", "blox", "bacon hair", "obby", "avatar", "spawn", "tycoon",
               "noob", "builderman", "in this town", "town", "mansion", "principal",
               "罗布乐思", "小镇", "房子", "邮递员"],
    "funny": ["funny", "fail", "fails", "laugh", "comedy", "prank", "ranking", "ranked",
              "top 10", "countdown", "sfx", "vine boom", "slip", "fell", "crash",
              "搞笑", "爆笑", "失败"],
    "girls": ["girl", "princess", "makeup", "cute", "fashion", "salon", "doll", "sparkle"],
    "horror": ["ghost", "vampire", "scary", "haunted", "demon", "monster", "haunted house",
               "creepy", "nightmare", "鬼", "恐怖", "怪物", "吸血鬼"],
    "satisfying": ["satisfying", "asmr", "oddly", "relaxing", "slime", "kinetic sand", "perfect fit",
                   "解压", "舒适"],
    "facts": ["did you know", "facts", "fact", "why", "mind blown", "science", "知识"],
    "kids": ["nursery", "lullaby", "baby shark", "toddler", "kids song", "abc song", "phonics",
             "儿歌", "宝宝", "幼儿"],
}


def classify(text: str) -> dict:
    """Return {category, channel, style, scores, reason}."""
    t = (text or "").lower()
    scores = {cat: sum(t.count(kw) for kw in kws) for cat, kws in CATEGORIES.items()}
    roblox, funny, girls, horror = scores["roblox"], scores["funny"], scores["girls"], scores["horror"]
    satisfying = scores.get("satisfying", 0)
    facts = scores.get("facts", 0)

    ranking_cues = sum(t.count(k) for k in ("ranking", "ranked", "top 10", "countdown", "#1", "number one"))
    if ranking_cues >= 1 and funny >= 1:
        cat, channel, style = "funny", "ch2", "funny"
        reason = f"ranking cues x{ranking_cues} + funny x{funny} -> ch2 ranking"
    elif scores.get("kids", 0) >= 2:
        cat, channel, style = "kids", None, None
        reason = f"kids content x{scores['kids']} - blocked (not kid channel rule)"
    elif satisfying >= 2 and roblox == 0:
        cat, channel, style = "satisfying", "ch3", "faceless"
        reason = f"satisfying x{satisfying} -> ch3 faceless"
    elif facts >= 2 and roblox == 0 and funny == 0:
        cat, channel, style = "facts", "ch3", "faceless"
        reason = f"facts x{facts} -> ch3 faceless narration"
    elif horror >= 2 and roblox == 0:
        cat, channel, style = "horror", "ch3", "faceless"
        reason = f"horror x{horror} (non-roblox) -> ch3 faceless"
    elif roblox >= 2 or (roblox >= 1 and horror >= 1):
        cat, channel, style = "roblox", "main", "roblox"
        reason = f"roblox x{roblox} horror x{horror} -> main roblox"
    elif funny >= 2 and funny >= roblox:
        cat, channel, style = "funny", "ch2", "funny"
        reason = f"funny x{funny} dominates roblox x{roblox} -> ch2 funny"
    elif roblox == 1 and funny == 0:
        cat, channel, style = "roblox", "main", "roblox"
        reason = "single roblox cue, no funny cues -> main roblox"
    else:
        top = max(scores.items(), key=lambda kv: kv[1])
        cat, channel, style = top[0], None, None
        reason = f"no locked channel for category '{top[0]}' (scores {scores}) - user decision needed"
    return {"category": cat, "channel": channel, "style": style, "scores": scores, "reason": reason}


def route(text: str) -> tuple[str, str] | None:
    """(channel, style) or None when unrouted."""
    r = classify(text)
    if r["channel"] is None:
        return None
    return r["channel"], r["style"]


def main(argv=None) -> int:
    import sys

    argv = list(sys.argv[1:] if argv is None else argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if argv and argv[0] == "--transcript" and len(argv) > 1:
        import json

        from pathlib import Path

        data = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        text = " ".join(s.get("text", "") if isinstance(s, dict) else str(s) for s in data)
    else:
        text = " ".join(argv)
    r = classify(text)
    print(f"category={r['category']} channel={r['channel']} style={r['style']}")
    print(f"scores={r['scores']}")
    print(f"reason: {r['reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
