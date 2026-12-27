import json
import re
from dataclasses import dataclass


class RewriteError(Exception):
    pass


@dataclass
class ScriptSegment:
    start: float
    end: float
    english_text: str


@dataclass
class Metadata:
    title: str
    description: str
    tags: list[str]


def _strip_fences(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text


def parse_script_json(text: str) -> list[ScriptSegment]:
    try:
        data = json.loads(_strip_fences(text))
    except Exception as exc:
        raise RewriteError(f"invalid script JSON: {exc}") from exc
    if not isinstance(data, list):
        raise RewriteError("script JSON must be a list")
    out = []
    for item in data:
        try:
            seg = ScriptSegment(start=float(item["start"]), end=float(item["end"]), english_text=str(item["english_text"]).strip())
        except Exception as exc:
            raise RewriteError(f"bad script segment: {item!r}") from exc
        if seg.start < 0 or seg.end <= seg.start:
            raise RewriteError(f"invalid timestamps: {seg}")
        if out and seg.start < out[-1].end:
            raise RewriteError(f"overlapping/out-of-order timestamps: {seg} after {out[-1]}")
        if seg.english_text:
            out.append(seg)
    return out


def _transcript_block(segments) -> str:
    # Per-line word budget (English TTS ~2.5 words/sec): rewritten lines that
    # exceed their window cannot be synced without extreme speed-up or cuts.
    return "\n".join(
        f"[{s.start:.1f}-{s.end:.1f} max {max(3, int((s.end - s.start) * 2.5))} words] {s.text}"
        for s in segments
    )


def _model_name() -> str:
    import os

    return os.environ.get("GEMINI_MODEL", "gemini-flash-latest")


def _generate_text(api_key: str, prompt: str, image_paths) -> str:
    import google.generativeai as genai

    genai.configure(api_key=api_key)
    model = genai.GenerativeModel(_model_name())
    parts = [prompt]
    if image_paths:
        from PIL import Image

        for p in image_paths:
            parts.append(Image.open(p))
    response = model.generate_content(parts)
    return response.text


def _rewrite_prompt(segments) -> str:
    prompt = _rewrite_prompt_base(segments)
    try:
        from .audience import load_brief

        brief = load_brief()
    except Exception:
        brief = ""
    if brief:
        prompt += "\n\nAUDIENCE BRIEF FROM REAL VIEWER DATA (obey this):\n" + brief[:4000]
    try:
        from .mistakes import load_mistake_brief

        mistakes = load_mistake_brief()
    except Exception:
        mistakes = ""
    if mistakes:
        prompt += "\n\nMISTAKE COUNTER - NEVER repeat these past mistakes:\n" + mistakes[:2500]
    return prompt


def _rewrite_prompt_base(segments) -> str:
    return (
        "Rewrite this Chinese video transcript in English. Keep the same facts, order and meaning, "
        "but use different wording. Use natural American English with modern American slang, humor "
        "and real emotion so it sounds like a human storyteller, never robotic or AI-generated. "
        "Start with a strong hook in the first segment that teases the biggest payoff without spoiling it. "
        "Add brief original commentary and unique observations where the visuals allow, to give viewers "
        "real value; keep it varied, never repetitive or generic. Do not invent events, fake reactions, "
        "or details that are not in the transcript/visuals, and do not add filler. The segments together "
        "must read as one continuous flowing paragraph matching the exact total duration. "
        "STRICT word budget: each segment's English must fit within the "
        "'max N words' shown for that segment - short, punchy lines only, drop details if needed. "
        "Each rewritten segment must fit its [start-end] time window and "
        "describe what is visible at that moment. Return ONLY a JSON array: "
        '[{"start": number, "end": number, "english_text": "..."}]\n\n' + _transcript_block(segments)
    )


def _fallback_providers() -> list:
    try:
        from .critique import build_providers

        return [p for p in build_providers() if p.name != "gemini"]
    except Exception:
        return []


def _retime_to(parsed: list[ScriptSegment], segments) -> list[ScriptSegment] | None:
    """Restore our exact timestamps onto provider text (order preserved)."""
    if len(parsed) != len(segments):
        return None
    return [ScriptSegment(s.start, s.end, p.english_text) for s, p in zip(segments, parsed)]


def _rewrite_chunked(segments, providers, chunk_size: int = 10) -> list[ScriptSegment]:
    """Rewrite in small chunks: reasoning/free providers truncate full-length scripts."""
    out: list[ScriptSegment] = []
    for i in range(0, len(segments), chunk_size):
        chunk = segments[i:i + chunk_size]
        parsed = None
        for provider in providers:
            try:
                cand = parse_script_json(provider.call(_rewrite_prompt(chunk)))
            except Exception:  # noqa: BLE001
                continue
            parsed = _retime_to(cand, chunk)
            if parsed is not None:
                break
        if parsed is None:
            raise RewriteError(f"chunked fallback failed at segment {i}")
        out.extend(parsed)
    return out


def rewrite_script(segments, frames, api_key: str) -> list[ScriptSegment]:
    prompt = _rewrite_prompt(segments)
    image_paths = [getattr(f, "path", f) for f in (frames or [])]
    attempts = [(prompt, image_paths), (prompt, [])] if image_paths else [(prompt, [])]
    last_error: Exception | None = None
    last_raw = ""
    for p, imgs in attempts:
        try:
            raw = _generate_text(api_key, p, imgs)
            last_raw = raw
            parsed = parse_script_json(raw)
        except Exception as exc:  # noqa: BLE001 - vision/quota/parse all fall back
            last_error = exc
            continue
        if parsed:
            return parsed
        last_error = RewriteError("empty script")
    # Repair re-prompt: show the model its broken output and ask for valid JSON only.
    repair_prompt = (
        prompt
        + f"\n\nYour previous reply was invalid ({last_error}). Previous reply:\n{last_raw[:2000]}\n"
        + 'Reply with ONLY a corrected JSON array: [{"start": number, "end": number, "english_text": "..."}]'
    )
    try:
        parsed = parse_script_json(_generate_text(api_key, repair_prompt, []))
        if parsed:
            return parsed
    except Exception as exc:  # noqa: BLE001
        last_error = exc
    # Gemini free quota is only 20 requests/day/model: fall back to other free
    # providers (OpenRouter/Groq/NVIDIA/FreeLLM) before giving up.
    def _valid_script(text: str) -> bool:
        try:
            return bool(parse_script_json(text))
        except Exception:
            return False

    fallback_text = _fallback_generate(prompt, validator=_valid_script)
    if fallback_text:
        retimed = _retime_to(parse_script_json(fallback_text), segments)
        if retimed is not None:
            return retimed
    providers = _fallback_providers()
    if providers:
        try:
            return _rewrite_chunked(segments, providers)
        except Exception as exc:  # noqa: BLE001
            last_error = exc
    raise RewriteError(f"script rewrite failed: {last_error}")


def _fallback_generate(prompt: str, validator=None) -> str | None:
    try:
        from .critique import build_providers

        for provider in build_providers():
            if provider.name == "gemini":
                continue
            try:
                text = provider.call(prompt)
            except Exception:  # noqa: BLE001
                continue
            if validator is not None and not validator(text):
                continue
            return text
    except Exception:  # noqa: BLE001
        pass
    return None


def same_timing(a: list[ScriptSegment], b: list[ScriptSegment]) -> bool:
    return len(a) == len(b) and all(
        abs(x.start - y.start) < 0.01 and abs(x.end - y.end) < 0.01 for x, y in zip(a, b)
    )


def _revise_prompt(script, report: dict) -> str:
    lines = "\n".join(f'{{"start": {s.start}, "end": {s.end}, "english_text": {json.dumps(s.english_text)}}}' for s in script)
    bad = "\n".join(f"- BAD: {b}" for b in report.get("all_bad", []))
    fix = "\n".join(f"- FIX: {f}" for f in report.get("all_fix", []))
    return (
        "Revise this narration script using the critics' feedback. Keep the natural American voice, "
        "strong hook, humor and emotion; add original commentary where it helps; invent no new events. "
        "Keep EXACTLY the same timestamps "
        "and the same number of segments. Return ONLY a JSON array "
        '[{"start": number, "end": number, "english_text": "..."}].\n'
        f"CRITICS SAID:\n{bad}\n{fix}\n\nCURRENT SCRIPT:\n{lines}"
    )


def revise_script_with_critique(script, report: dict, api_key: str) -> list[ScriptSegment]:
    prompt = _revise_prompt(script, report)
    # 1) Gemini full revision
    try:
        revised = parse_script_json(_generate_text(api_key, prompt, []))
        if same_timing(script, revised):
            return revised
    except Exception:  # noqa: BLE001 - quota etc: fall through to free providers
        pass
    providers = _fallback_providers()
    # 2) Free providers, full script
    for provider in providers:
        try:
            cand = parse_script_json(provider.call(prompt))
        except Exception:  # noqa: BLE001
            continue
        retimed = _retime_to(cand, script)
        if retimed is not None:
            return retimed
    # 3) Chunked revision (reasoning providers truncate full-length output)
    out: list[ScriptSegment] = []
    for i in range(0, len(script), 10):
        chunk = script[i:i + 10]
        chunk_prompt = _revise_prompt(chunk, report)
        done = None
        for provider in providers:
            try:
                cand = parse_script_json(provider.call(chunk_prompt))
            except Exception:  # noqa: BLE001
                continue
            done = _retime_to(cand, chunk)
            if done is not None:
                break
        if done is None:
            raise RewriteError(f"revision failed at segment {i} (all providers)")
        out.extend(done)
    return out


def revise_metadata_with_critique(metadata, report: dict, api_key: str) -> Metadata:
    bad = "\n".join(f"- BAD: {b}" for b in report.get("all_bad", []))
    fix = "\n".join(f"- FIX: {f}" for f in report.get("all_fix", []))
    prompt = (
        "Revise this YouTube metadata using the critics' feedback. Return ONLY JSON: "
        '{"title": "...", "description": "...", "tags": ["..."]}. Title max 100 characters.\n'
        f"CRITICS SAID:\n{bad}\n{fix}\n\nCURRENT:\nTitle: {metadata.title}\nDescription: {metadata.description}\nTags: {metadata.tags}"
    )
    def _from_data(data) -> Metadata:
        if not isinstance(data, dict):
            raise RewriteError("metadata revision did not return an object")
        return Metadata(
            title=(str(data.get("title", "")).strip()[:100] or metadata.title),
            description=str(data.get("description", metadata.description)).strip(),
            tags=[str(t) for t in data.get("tags", metadata.tags)][:15],
        )

    try:
        return _from_data(json.loads(_strip_fences(_generate_text(api_key, prompt, []))))
    except Exception:  # noqa: BLE001 - Gemini quota out: free providers revise instead
        pass
    for provider in _fallback_providers():
        try:
            return _from_data(json.loads(_strip_fences(provider.call(prompt))))
        except Exception:  # noqa: BLE001
            continue
    raise RewriteError("metadata revision failed (all providers)")


def make_metadata(script, api_key: str) -> Metadata:
    text = "\n".join(s.english_text for s in script)
    prompt = (
        "Write YouTube metadata in English for this narration. Return ONLY JSON: "
        '{"title": "...", "description": "...", "tags": ["...", "..."]}. '
        "Title max 100 characters.\n\n" + text
    )
    try:
        raw = _generate_text(api_key, prompt, [])
    except Exception:  # noqa: BLE001 - Gemini quota out: try free fallback providers
        raw = _fallback_generate(prompt)
        if not raw:
            raise
    try:
        data = json.loads(_strip_fences(raw))
    except Exception as exc:
        raise RewriteError(f"invalid metadata JSON: {exc}") from exc
    title = str(data.get("title", "")).strip()[:100] or "Untitled video"
    description = str(data.get("description", "")).strip()
    tags = [str(t) for t in data.get("tags", [])][:15]
    return Metadata(title=title, description=description, tags=tags)
