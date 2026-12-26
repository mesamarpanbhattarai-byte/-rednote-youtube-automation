import json
import os
import statistics
import urllib.request
from dataclasses import dataclass
from typing import Callable


@dataclass
class Provider:
    name: str
    call: Callable[[str], str]


@dataclass
class Critique:
    provider: str
    score: int | None
    good: list[str]
    bad: list[str]
    fix: list[str]

    def to_dict(self) -> dict:
        return {"provider": self.provider, "score": self.score, "good": self.good, "bad": self.bad, "fix": self.fix}


def _env(env=None):
    return os.environ if env is None else env


def available_providers(env=None) -> list[str]:
    e = _env(env)
    names = []
    if e.get("GEMINI_API_KEY"):
        names.append("gemini")
    if e.get("GROQ_API_KEY"):
        names.append("groq")
    if e.get("OPENROUTER_API_KEY"):
        names.append("openrouter")
    if e.get("NVIDIA_API_KEY"):
        names.append("nvidia")
    if e.get("ORCAROUTER_API_KEY"):
        names.append("orcarouter")
    if e.get("FREE_LLM_API_KEY"):
        names.append("freellm")
    return names


def _openai_chat(api_key: str, base_url: str, model: str, prompt: str) -> str:
    body = json.dumps(
        {"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.2, "max_tokens": 6000}
    ).encode()
    req = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        },
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    # Reasoning models may return content=None (all tokens spent thinking); treat as empty.
    return data["choices"][0]["message"].get("content") or ""


def _anthropic_chat(api_key: str, base_url: str, model: str, prompt: str) -> str:
    """Anthropic Messages API shape (used by OrcaRouter): POST /v1/messages."""
    body = json.dumps(
        {"model": model, "max_tokens": 6000, "messages": [{"role": "user", "content": prompt}]}
    ).encode()
    req = urllib.request.Request(
        base_url.rstrip("/") + "/v1/messages",
        data=body,
        method="POST",
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        },
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    blocks = data.get("content") or []
    text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("text"))
    if text:
        return text
    choices = data.get("choices") or []
    if choices:
        return choices[0].get("message", {}).get("content") or ""
    return ""


def build_providers(env=None) -> list[Provider]:
    e = _env(env)
    providers: list[Provider] = []
    if e.get("GEMINI_API_KEY"):
        key = e["GEMINI_API_KEY"]

        def gemini_call(prompt, _key=key):
            from .rewrite import _generate_text

            return _generate_text(_key, prompt, [])

        providers.append(Provider("gemini", gemini_call))
    if e.get("GROQ_API_KEY"):
        key = e["GROQ_API_KEY"]
        model = e.get("GROQ_MODEL", "openai/gpt-oss-120b")
        providers.append(Provider("groq", lambda p, _k=key, _m=model: _openai_chat(_k, "https://api.groq.com/openai/v1", _m, p)))
    if e.get("OPENROUTER_API_KEY"):
        key = e["OPENROUTER_API_KEY"]
        model = e.get("OPENROUTER_MODEL", "openrouter/free")
        providers.append(Provider("openrouter", lambda p, _k=key, _m=model: _openai_chat(_k, "https://openrouter.ai/api/v1", _m, p)))
    if e.get("NVIDIA_API_KEY"):
        key = e["NVIDIA_API_KEY"]
        model = e.get("NVIDIA_MODEL", "nvidia/nemotron-3.5-lightning-30b-a3b")
        providers.append(Provider("nvidia", lambda p, _k=key, _m=model: _openai_chat(_k, "https://integrate.api.nvidia.com/v1", _m, p)))
    if e.get("ORCAROUTER_API_KEY"):
        key = e["ORCAROUTER_API_KEY"]
        base = e.get("ORCAROUTER_BASE_URL", "https://api.orcarouter.ai")
        model = e.get("ORCAROUTER_MODEL", "orcarouter/auto")
        providers.append(Provider("orcarouter", lambda p, _k=key, _b=base, _m=model: _anthropic_chat(_k, _b, _m, p)))
    if e.get("FREE_LLM_API_KEY") and e.get("FREE_LLM_MODEL"):
        key = e["FREE_LLM_API_KEY"]
        base = e.get("FREE_LLM_BASE_URL", "https://api.freellm.example/v1")
        model = e["FREE_LLM_MODEL"]
        providers.append(Provider("freellm", lambda p, _k=key, _b=base, _m=model: _openai_chat(_k, _b, _m, p)))
    return providers


def parse_critique_json(text: str, provider: str) -> Critique:
    from .rewrite import _strip_fences

    data = json.loads(_strip_fences(text))
    score = data.get("score")
    score = max(0, min(100, int(round(float(score))))) if score is not None else None
    def strs(v):
        return [str(x) for x in v] if isinstance(v, list) else []
    return Critique(provider=provider, score=score, good=strs(data.get("good")), bad=strs(data.get("bad")), fix=strs(data.get("fix")))


def aggregate(critiques: list[Critique]) -> dict:
    scores = [c.score for c in critiques if c.score is not None]
    avg = round(statistics.mean(scores), 1) if scores else None
    return {
        "providers": [c.provider for c in critiques],
        "avg_score": avg,
        "should_revise": bool(avg is not None and avg < 85),
        "all_bad": [b for c in critiques for b in c.bad],
        "all_fix": [f for c in critiques for f in c.fix],
        "critiques": [c.to_dict() for c in critiques],
    }


_CRITIC_INSTRUCTIONS = (
    "You are a strict YouTube quality critic. You are not here to please the creator and you "
    "must not soften your judgement to be liked: no praise unless it is genuinely earned, no "
    "generic compliments. Reply with ONLY JSON: "
    '{"score": 0-100, "good": ["..."], "bad": ["..."], "fix": ["..."]}. '
    "Rules: (1) Quote the exact bad line or phrase in every bad item. "
    "(2) Score cap: if there is a weak opening hook, an incomplete/truncated sentence, or a "
    "factual mismatch with the original, cap the score at 49. "
    "(3) List every real problem you find, even minor ones; 'good' may contain at most 2 items. "
    "(4) Each fix must say exactly what to change. Be specific: retention, clicks, factual mismatch. "
    "(5) Prefix every bad item with exactly one category: [HOOK], [PACING], [LENGTH], [AUDIENCE], "
    "[SCENE-MATCH] or [CUT]. "
    "(6) AUDIENCE TEST (mandatory): name the exact audience who will watch this and why they would "
    "click and stay; if you cannot, cap the score at 49. Say how to target that exact audience "
    "(title keywords, opening scene, thumbnail promise). "
    "(7) SCENE-MATCH TEST (mandatory): check every timestamped segment - does the voiceover line "
    "match the scene/action at that moment? List each mismatch and the exact timestamps to cut or tighten."
)


def _run_critics(prompt: str, providers: list[Provider]) -> dict:
    import time

    critiques = []
    for p in providers or []:
        last_exc = None
        for attempt in range(2):  # one retry: free APIs often 504/timeout transiently
            try:
                critiques.append(parse_critique_json(p.call(prompt), p.name))
                last_exc = None
                break
            except Exception as exc:  # noqa: BLE001 - a dead critic must not block the pipeline
                last_exc = exc
                if attempt == 0:
                    time.sleep(3)
        if last_exc is not None:
            print(f"critic {p.name} failed after retry: {last_exc}")
    return aggregate(critiques)


def critique_script(script_text: str, transcript_text: str, providers: list[Provider]) -> dict:
    prompt = (
        _CRITIC_INSTRUCTIONS
        + "\nCheck: does the rewritten script match the original transcript facts? Does it fit the "
        "visual/timing segments? Strong hook? Natural spoken English? Anything boring/confusing?\n"
        f"\nORIGINAL TRANSCRIPT:\n{transcript_text}\n\nREWRITTEN SCRIPT:\n{script_text}"
    )
    return _run_critics(prompt, providers)


def critique_metadata(metadata_text: str, script_text: str, providers: list[Provider]) -> dict:
    prompt = (
        _CRITIC_INSTRUCTIONS
        + "\nCheck: is the title clickable but honest? Clear description? Good tags? English?\n"
        f"\nMETADATA:\n{metadata_text}\n\nSCRIPT:\n{script_text}"
    )
    return _run_critics(prompt, providers)


def _providers_from_settings(settings) -> list[Provider]:
    env = {
        "GEMINI_API_KEY": getattr(settings, "gemini_api_key", "") or None,
        "GROQ_API_KEY": getattr(settings, "groq_api_key", "") or None,
        "OPENROUTER_API_KEY": getattr(settings, "openrouter_api_key", "") or None,
        "NVIDIA_API_KEY": getattr(settings, "nvidia_api_key", "") or None,
        "NVIDIA_MODEL": getattr(settings, "nvidia_model", "") or None,
        "ORCAROUTER_API_KEY": getattr(settings, "orcarouter_api_key", "") or None,
        "ORCAROUTER_BASE_URL": getattr(settings, "orcarouter_base_url", "") or None,
        "ORCAROUTER_MODEL": getattr(settings, "orcarouter_model", "") or None,
        "FREE_LLM_API_KEY": getattr(settings, "freellm_api_key", "") or None,
        "FREE_LLM_BASE_URL": getattr(settings, "freellm_base_url", "") or None,
        "FREE_LLM_MODEL": getattr(settings, "freellm_model", "") or None,
        "GROQ_MODEL": getattr(settings, "groq_model", "") or None,
        "OPENROUTER_MODEL": getattr(settings, "openrouter_model", "") or None,
    }
    # build_providers expects truthy values; drop Nones and empty model overrides
    env = {k: v for k, v in env.items() if v}
    return build_providers(env)


def critique_and_revise_script(script, segments, settings):
    """Run the critic panel; revise once via Gemini if flagged. Never raises."""
    providers = _providers_from_settings(settings)
    if not providers:
        return script
    script_text = "\n".join(f"[{s.start:.1f}-{s.end:.1f}] {s.english_text}" for s in script)
    transcript_text = "\n".join(f"[{s.start:.1f}-{s.end:.1f}] {s.text}" for s in segments)
    report = critique_script(script_text, transcript_text, providers)
    print(f"critics(script): providers={report['providers']} avg={report['avg_score']} revise={report['should_revise']}")
    for bad in report["all_bad"]:
        print(f"  critic-bad: {bad}")
    if settings and getattr(settings, "save_critique_report", None):
        settings.save_critique_report("script", report)
    if not report["should_revise"]:
        return script
    try:
        from .rewrite import revise_script_with_critique

        return revise_script_with_critique(script, report, settings.gemini_api_key)
    except Exception as exc:  # noqa: BLE001
        print(f"script revision failed, keeping original: {exc}")
        return script


def critique_and_revise_metadata(metadata, script, settings):
    providers = _providers_from_settings(settings)
    if not providers:
        return metadata
    script_text = "\n".join(s.english_text for s in script)
    meta_text = f"Title: {metadata.title}\nDescription: {metadata.description}\nTags: {', '.join(metadata.tags)}"
    report = critique_metadata(meta_text, script_text, providers)
    print(f"critics(metadata): providers={report['providers']} avg={report['avg_score']} revise={report['should_revise']}")
    for bad in report["all_bad"]:
        print(f"  critic-bad: {bad}")
    if settings and getattr(settings, "save_critique_report", None):
        settings.save_critique_report("metadata", report)
    if not report["should_revise"]:
        return metadata
    try:
        from .rewrite import revise_metadata_with_critique

        return revise_metadata_with_critique(metadata, report, settings.gemini_api_key)
    except Exception as exc:  # noqa: BLE001
        print(f"metadata revision failed, keeping original: {exc}")
        return metadata
