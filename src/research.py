"""YouTube research engine for metadata.

Distills YouTube's official recommendation principles (see
https://www.youtube.com/howyoutubeworks/recommendations/ - the system aims to
anticipate and meet user needs through relevant, satisfying viewing, using
viewing behaviour, likes/dislikes, subscriptions and satisfaction-survey
feedback, plus channel reputation/quality and search relevance, engagement
and quality), has every available AI provider propose title/description/
tags/hashtags independently, then synthesizes the best elements.
Practical rules follow from those principles: strong honest hook in the
title's first characters (CTR without clickbait mismatch, which satisfaction
surveys punish), retention-friendly description, specific long-tail tags for
search relevance, few niche hashtags, and synthetic-media disclosure.
"""
import json
from dataclasses import dataclass

OFFICIAL_PRINCIPLES = [
    "Recommendations aim to anticipate and meet user needs through relevant, satisfying viewing experiences.",
    "Signals include viewing behaviour, likes/dislikes, subscriptions and satisfaction-survey feedback - a title that overpromises (clickbait mismatch) hurts satisfaction and future recommendations.",
    "Search surfaces videos by relevance, engagement and quality - specific long-tail keywords in title/description/tags help relevance.",
    "Channel reputation and quality affect how, when and to whom content is surfaced; consistent topic/niche helps the system classify the channel.",
    "Retention matters: hooks in the first seconds and satisfying payoffs keep viewers watching (videos people actually watch and enjoy get pushed).",
    "Up Next/session relevance: titles/descriptions that clearly signal the topic help related-video suggestions.",
    "Realistic AI-generated or altered content must be disclosed to YouTube (synthetic media label).",
]


@dataclass
class Proposal:
    title: str
    description: str
    tags: list[str]
    hashtags: list[str]
    provider: str | None = None


def _normalize_hashtags(raw) -> list[str]:
    out: list[str] = []
    seen = set()
    for item in raw or []:
        tag = str(item).strip().lstrip("#").replace(" ", "")
        if not tag:
            continue
        key = tag.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append("#" + tag)
        if len(out) >= 5:
            break
    return out


def parse_proposal_json(text: str, provider: str | None = None) -> Proposal:
    from .rewrite import _strip_fences

    data = json.loads(_strip_fences(text))
    if not isinstance(data, dict):
        raise ValueError("proposal must be a JSON object")
    tags = [str(t).strip() for t in data.get("tags", []) if str(t).strip()]
    return Proposal(
        title=str(data.get("title", "")).strip(),
        description=str(data.get("description", "")).strip(),
        tags=tags[:15],
        hashtags=_normalize_hashtags(data.get("hashtags", [])),
        provider=provider,
    )


def build_research_prompt(script_text: str) -> str:
    principles = "\n".join(f"- {p}" for p in OFFICIAL_PRINCIPLES)
    prompt = (
        "You are a YouTube growth researcher. Propose optimal metadata for this video script.\n"
        f"OFFICIAL YOUTUBE PRINCIPLES:\n{principles}\n\n"
        "Rules:\n"
        "- Title: front-load the hook and main keyword in the first 40 characters; keep the whole "
        "title at most 60 characters when possible (hard max 100); honest, no clickbait mismatch.\n"
        "- Description: 2-line hook first, then a keyword-rich summary, then optional chapter "
        "timestamps (absolute times), then 3-5 niche hashtags at the very end. Genuinely useful, no stuffing.\n"
        "- Tags: 10-15 specific long-tail keyword phrases viewers actually search (mix broad + very "
        "specific), no generic filler, no duplicates.\n"
        "- Hashtags: 3-5 niche hashtags only (YouTube shows the first 3 above the title; more is ignored).\n"
        "Return ONLY JSON: {\"title\": \"...\", \"description\": \"...\", \"tags\": [\"...\"] , \"hashtags\": [\"...\"]}\n\n"
        f"SCRIPT:\n{script_text}"
    )
    try:
        from .audience import load_brief

        brief = load_brief()
    except Exception:
        brief = ""
    if brief:
        prompt += "\n\nAUDIENCE BRIEF FROM REAL VIEWER DATA (use these retention lessons):\n" + brief[:3000]
    try:
        from .viral_research import load_viral_patterns

        viral = load_viral_patterns()
    except Exception:
        viral = ""
    if viral:
        prompt += "\n\nVIRAL PATTERNS FROM WINNING VIDEOS IN OUR SECTOR (apply these):\n" + viral[:3000]
    try:
        from .mistakes import load_mistake_brief

        mistakes = load_mistake_brief()
    except Exception:
        mistakes = ""
    if mistakes:
        prompt += "\n\nMISTAKE COUNTER (never repeat these):\n" + mistakes[:2000]
    return prompt


def _build_metadata(proposal: Proposal, fallback_title: str = "Untitled video"):
    title = proposal.title[:100] or fallback_title
    description = proposal.description.strip()
    tags: list[str] = []
    seen = set()
    total = 0
    for t in proposal.tags:
        if t.lower() in seen:
            continue
        if total + len(t) + 1 > 480:  # YouTube tag budget (~500 chars)
            break
        seen.add(t.lower())
        tags.append(t)
        total += len(t) + 1
    if proposal.hashtags:
        line = " ".join(proposal.hashtags)
        if line not in description:
            description = (description + "\n\n" + line).strip()
    return _metadata_cls(title=title, description=description, tags=tags)


def _metadata_cls(title, description, tags):
    from .rewrite import Metadata

    return Metadata(title=title, description=description, tags=tags)


def research_metadata(script, providers=None, settings=None):
    """Every AI proposes metadata; a synthesizer combines the best parts.

    Returns (Metadata, report). Raises only if no provider produced a proposal;
    callers should fall back to plain metadata generation in that case.
    """
    if providers is None:
        from .critique import _providers_from_settings, build_providers

        providers = _providers_from_settings(settings) if settings is not None else build_providers()
    script_text = "\n".join(s.english_text for s in script)
    prompt = build_research_prompt(script_text)
    proposals: list[Proposal] = []
    for p in providers or []:
        try:
            proposals.append(parse_proposal_json(p.call(prompt), p.name))
        except Exception as exc:  # noqa: BLE001 - one dead researcher must not block the rest
            print(f"researcher {p.name} failed: {exc}")
    if not proposals:
        raise RuntimeError("no metadata proposals from any provider")

    final = proposals[0]
    synthesized = False
    if len(proposals) >= 2:
        synth_provider = next((p for p in providers if p.name == "gemini"), providers[0])
        combined = "\n\n".join(
            f"--- Proposal by {p.provider} ---\nTitle: {p.title}\nDescription: {p.description}\nTags: {p.tags}\nHashtags: {p.hashtags}"
            for p in proposals
        )
        synth_prompt = (
            "SYNTHESIZE the single best metadata proposal from the candidates below, keeping the "
            "strongest hook title (<=60 chars ideal), the clearest description structure and the "
            "most specific tags. Return ONLY JSON: "
            '{"title": "...", "description": "...", "tags": ["..."], "hashtags": ["..."]}\n\n' + combined
        )
        try:
            final = parse_proposal_json(synth_provider.call(synth_prompt), synth_provider.name)
            synthesized = True
        except Exception as exc:  # noqa: BLE001
            print(f"metadata synthesis failed, using first proposal: {exc}")
    md = _build_metadata(final)
    # Search-SEO pass: deterministic fixes so search traffic keeps flowing
    # even when browse/suggested push pauses (the usual view freeze).
    try:
        from .seo import apply_seo_fixes

        md, seo_before, seo_after = apply_seo_fixes(md, script_text)
        print(f"seo score: {seo_before['score']} -> {seo_after['score']} issues left: {seo_after['issues']}")
    except Exception as exc:  # noqa: BLE001 - SEO is best-effort, never block upload
        print(f"seo pass skipped: {exc}")
    report = {
        "proposals": [{"provider": p.provider, "title": p.title} for p in proposals],
        "synthesized": synthesized,
    }
    return md, report


def research_metadata_with_settings(script, settings):
    """Production entry point: research panel, falling back to plain generation."""
    try:
        md, report = research_metadata(script, settings=settings)
        print(f"research proposals: {report['proposals']} synthesized={report['synthesized']}")
        print(f"research title: {md.title}")
        return md
    except Exception as exc:  # noqa: BLE001
        print(f"research metadata failed, falling back: {exc}")
        from .rewrite import make_metadata

        return make_metadata(script, settings.gemini_api_key)
