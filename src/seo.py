"""Search-SEO system for YouTube traffic.

Browse/suggested traffic freezes when the algorithm's test pool ends.
Search traffic is evergreen: it keeps arriving as long as the video
matches what viewers type. This module scores title/description/tags
for search (primary keyword early in the title, keyword in the first
2 description lines, long-tail tags, chapters, hashtags) and applies
deterministic fixes - no keyword stuffing, no clickbait mismatch.
"""
import re
from collections import Counter

SECTOR_TERMS = ["roblox", "in this town", "rblx", "roblox stories", "roblox short"]
STOP = {
    "the", "and", "for", "with", "this", "that", "then", "when", "what", "were",
    "was", "are", "but", "not", "you", "your", "our", "into", "from", "have",
    "has", "had", "all", "one", "day", "every", "just", "like", "over", "after",
    "before", "because", "about", "really", "very", "went", "got", "get", "made",
}


def _tokens(text: str) -> list[str]:
    return [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z']+", text or "")]


def extract_keywords(script_text: str, style: str = "roblox", limit: int = 20) -> list[str]:
    """Long-tail + sector keywords viewers actually search for."""
    text = (script_text or "").lower()
    words = [w for w in _tokens(text) if w not in STOP and len(w) > 2]
    counts = Counter(words)
    out: list[str] = []
    seen = set()

    def add(k: str):
        k = k.strip().lower()
        if k and k not in seen:
            seen.add(k)
            out.append(k)

    style = (style or "").lower()
    sector_hint = any(s in text for s in ("roblox", "in this town", "rblx", "town"))
    if sector_hint and style in ("roblox", "", "other"):
        for t in SECTOR_TERMS:
            add(t)
        add("in this town roblox story")
    # bigrams/combos FIRST (long-tail phrases rank in search; singles fill last)
    bigrams = Counter(zip(words, words[1:]))
    for (a, b), _ in bigrams.most_common(10):
        add(f"{a} {b}")
    for w, _ in counts.most_common(6):
        if sector_hint:
            add(f"in this town {w}")
            add(f"roblox {w} story")
        else:
            add(f"{w} story")
            add(f"funny {w} story")
    for w, _ in counts.most_common(12):
        add(w)
    if style == "girls":
        add("roblox girl story")
    elif style == "funny":
        add("funny roblox story")
    return out[:limit]


def primary_keyword(title: str, keywords: list[str]) -> str:
    t = (title or "").lower()
    for k in keywords:
        if k in t:
            return k
    return keywords[0] if keywords else ""


def score_seo(metadata, keywords: list[str] | None = None) -> dict:
    """0-100 search score + concrete issues. Pure/deterministic."""
    title = (getattr(metadata, "title", "") or "")
    desc = (getattr(metadata, "description", "") or "")
    tags = list(getattr(metadata, "tags", None) or [])
    kw = primary_keyword(title, keywords or [])
    issues: list[str] = []
    score = 100

    if not title:
        issues.append("[TITLE] missing title")
        score -= 40
    else:
        if len(title) > 60:
            issues.append(f"[TITLE] {len(title)} chars - over 60, gets cut on mobile; front-load the keyword")
            score -= 15
        if kw and title.lower().find(kw) > 40:
            issues.append(f"[TITLE] primary keyword '{kw}' starts after char 40 - move it to the front")
            score -= 15
    first2 = " ".join(desc.splitlines()[:2]).lower()
    if kw and kw not in first2:
        issues.append(f"[DESCRIPTION] primary keyword '{kw}' missing from first 2 lines (search reads these first)")
        score -= 20
    if len(desc) < 120:
        issues.append("[DESCRIPTION] too short (<120 chars) - add a keyword-rich summary + chapters")
        score -= 10
    if "00:" not in desc:
        issues.append("[DESCRIPTION] no chapter timestamps (00:00 ...) - chapters help search + retention")
        score -= 10
    if len(tags) < 8:
        issues.append(f"[TAGS] only {len(tags)} tags - search needs 10-15 specific long-tail tags")
        score -= 15
    long_tail = sum(1 for t in tags if len(str(t).split()) >= 3)
    if tags and long_tail < 3:
        issues.append("[TAGS] fewer than 3 long-tail tags (3+ words) - viewers search phrases, not single words")
        score -= 10
    if sum(len(t) + 1 for t in tags) > 480:
        issues.append("[TAGS] over YouTube's ~500 char tag budget - last tags get dropped")
        score -= 10
    if "#" not in desc:
        issues.append("[HASHTAGS] no hashtags in description - end with 3-5 niche hashtags")
        score -= 5
    # Zack/Jack pattern: question titles earn the click (open-loop curiosity)
    if "?" in title:
        score = min(100, score + 5)
    return {"score": max(0, score), "issues": issues, "primary_keyword": kw}


def apply_seo_fixes(metadata, script_text: str, style: str = "roblox"):
    """Deterministic fixes. Returns (new_metadata, before_report, after_report).

    Never changes the title's meaning: only front-loads the primary keyword
    when missing/late and the result still fits 100 chars.
    """
    from .rewrite import Metadata

    keywords = extract_keywords(script_text, style=style)
    primary = primary_keyword(metadata.title, keywords) or (keywords[0] if keywords else "")
    before = score_seo(metadata, keywords)

    title = metadata.title.strip()
    sector = set(SECTOR_TERMS) | {"in this town roblox story", "roblox girl story", "funny roblox story"}
    if primary and primary in sector and primary not in title.lower() and len(primary) + 3 + len(title) <= 100:
        # Only ever front-load a real sector keyword - never a random script word.
        cap = primary.title() if primary not in ("rblx",) else "Roblox"
        title = f"{cap}: {title}"[:100]
    elif primary and title.lower().find(primary) > 40 and len(title) <= 100:
        # move the keyword phrase to the front cleanly
        idx = title.lower().find(primary)
        rest = (title[:idx] + title[idx + len(primary):]).strip(" :-—|")
        title = f"{primary.title()} - {rest}"[:100] if rest else title

    if len(title) > 60:  # hard cap: mobile truncation kills CTR (mistake counter)
        cut = title[:60]
        title = cut.rsplit(" ", 1)[0].strip() if " " in cut else cut
    # Recompute primary AFTER truncation so description insertion matches the
    # keyword scorers will actually see in the final title.
    if primary and primary not in title.lower():
        primary = primary_keyword(title, keywords) or primary

    desc = metadata.description.strip()
    tags: list[str] = []
    seen = set()
    total = 0
    for t in list(metadata.tags or []) + keywords:
        t = str(t).strip()
        if not t or t.lower() in seen:
            continue
        if total + len(t) + 1 > 480:
            break
        seen.add(t.lower())
        tags.append(t)
        total += len(t) + 1
        if len(tags) >= 15:
            break

    if primary and primary not in " ".join(desc.splitlines()[:2]).lower():
        hook_line = desc.splitlines()[0] if desc else title
        desc = f"{hook_line}\nWatch this {primary} story unfold - {desc}" if desc else f"Watch this {primary} story unfold."
    if "00:" not in desc and len(desc) < 4500:
        chapters = "00:00 The strange rule\n00:07 It all starts\n00:20 Things get worse\n00:40 The big payoff"
        desc = desc + "\n\nChapters:\n" + chapters
    hashtags = [primary.replace(" ", "")] if primary else []
    for h in ("roblox", "shorts"):
        tag = "#" + h
        if tag not in desc and ("#" + primary.replace(" ", "")) not in desc:
            hashtags.append(h)
    tag_line = " ".join("#" + h.lstrip("#").replace(" ", "") for h in hashtags if h)
    if tag_line and tag_line not in desc:
        desc = desc + "\n\n" + tag_line

    fixed = Metadata(title=title[:100], description=desc, tags=tags)
    after = score_seo(fixed, keywords)
    return fixed, before, after
