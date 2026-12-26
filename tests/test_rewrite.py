import json

import pytest

import src.rewrite as rewrite
from src.rewrite import RewriteError, ScriptSegment, _rewrite_prompt, parse_script_json, rewrite_script


def test_rewrite_prompt_has_viral_script_rules():
    from src.transcribe import Segment as _Seg

    p = _rewrite_prompt([_Seg(0, 2, "hello world")]).lower()
    assert "american" in p and "slang" in p
    assert "hook" in p
    assert "commentary" in p
    assert "invent" in p


def test_rewrite_prompt_has_word_budgets():
    from src.transcribe import Segment as _Seg

    p = _rewrite_prompt([_Seg(0, 2, "hello world")])
    assert "max 5 words" in p


def test_parse_script_json_preserves_timestamps():
    text = json.dumps([{"start": 0, "end": 4, "english_text": "Hello there."}])
    out = parse_script_json(text)
    assert out[0].start == 0 and out[0].end == 4 and out[0].english_text == "Hello there."


def test_parse_script_json_invalid_raises():
    with pytest.raises(RewriteError):
        parse_script_json("not json")


def test_rewrite_falls_back_to_text_only(monkeypatch):
    calls = {"n": 0}

    def fake_generate(api_key, prompt, image_paths):
        calls["n"] += 1
        if image_paths:
            raise RuntimeError("vision quota")
        return json.dumps([{"start": 0, "end": 4, "english_text": "Fallback line."}])

    monkeypatch.setattr(rewrite, "_generate_text", fake_generate)
    from src.transcribe import Segment

    from types import SimpleNamespace

    out = rewrite_script([Segment(0, 4, "你好")], frames=[SimpleNamespace(path="f.jpg")], api_key="k")
    assert out[0].english_text == "Fallback line."
    assert calls["n"] == 2


def test_rewrite_empty_script_raises(monkeypatch):
    monkeypatch.setattr(rewrite, "_generate_text", lambda *a, **k: "[]")
    # Hermetic: no fallback providers regardless of ambient env keys/order.
    import src.critique as critique

    monkeypatch.setattr(critique, "build_providers", lambda env=None: [])
    from src.transcribe import Segment

    with pytest.raises(RewriteError):
        rewrite_script([Segment(0, 4, "你好")], frames=[], api_key="k")


def test_rewrite_falls_back_when_gemini_quota_exceeded(monkeypatch):
    def raising_generate(api_key, prompt, image_paths):
        raise RuntimeError("429 quota exceeded")

    monkeypatch.setattr(rewrite, "_generate_text", raising_generate)

    import src.critique as critique

    def fake_build_providers(env=None):
        return [
            critique.Provider("groq", lambda prompt: "truncated json {"),
            critique.Provider("openrouter", lambda prompt: json.dumps(
                [{"start": 0, "end": 4, "english_text": "Fallback provider line."}]
            )),
        ]

    monkeypatch.setattr(critique, "build_providers", fake_build_providers)
    from src.transcribe import Segment

    out = rewrite_script([Segment(0, 4, "你好")], frames=[], api_key="k")
    assert out[0].english_text == "Fallback provider line."


def test_rewrite_chunked_fallback_handles_long_scripts(monkeypatch):
    import re

    def raising_generate(api_key, prompt, image_paths):
        raise RuntimeError("429 quota exceeded")

    monkeypatch.setattr(rewrite, "_generate_text", raising_generate)

    import src.critique as critique

    def chunk_provider(prompt):
        # Fail full-size prompts (simulate truncation), succeed on chunks.
        times = re.findall(r"\[(\d+\.\d+)-(\d+\.\d+)", prompt)
        if len(times) > 10:
            return "truncated {"
        return json.dumps([
            {"start": float(a), "end": float(b), "english_text": "chunked line"}
            for a, b in times
        ])

    monkeypatch.setattr(critique, "build_providers", lambda env=None: [critique.Provider("groq", chunk_provider)])
    from src.transcribe import Segment

    segs = [Segment(i * 4.0, i * 4.0 + 4.0, f"line {i}") for i in range(25)]
    out = rewrite_script(segs, frames=[], api_key="k")
    assert len(out) == 25
    assert all(s.english_text == "chunked line" for s in out)


def test_revise_script_falls_back_when_gemini_quota_out(monkeypatch):
    import src.critique as critique
    from src.rewrite import revise_script_with_critique

    monkeypatch.setattr(rewrite, "_generate_text", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("429 quota")))
    script = [ScriptSegment(0, 4, "draft one"), ScriptSegment(4, 8, "draft two")]

    def fake_provider(prompt):
        return json.dumps([
            {"start": 0, "end": 4, "english_text": "revised by groq"},
            {"start": 4, "end": 8, "english_text": "second revised"},
        ])

    monkeypatch.setattr(critique, "build_providers", lambda env=None: [critique.Provider("groq", fake_provider)])
    out = revise_script_with_critique(script, {"all_bad": ["weak hook"], "all_fix": ["stronger hook"]}, api_key="k")
    assert out[0].english_text == "revised by groq"


def test_revise_metadata_falls_back_when_gemini_quota_out(monkeypatch):
    import src.critique as critique
    from src.rewrite import Metadata, revise_metadata_with_critique

    monkeypatch.setattr(rewrite, "_generate_text", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("429 quota")))

    def fake_provider(prompt):
        return json.dumps({"title": "Short Better Title", "description": "new desc", "tags": ["a"]})

    monkeypatch.setattr(critique, "build_providers", lambda env=None: [critique.Provider("groq", fake_provider)])
    md = revise_metadata_with_critique(
        Metadata(title="A very long draft title that goes on and on and on and on forever", description="old", tags=[]),
        {"all_bad": ["too long"], "all_fix": ["shorten"]},
        api_key="k",
    )
    assert md.title == "Short Better Title"


def test_rewrite_retimes_fallback_output_by_order(monkeypatch):
    def raising_generate(api_key, prompt, image_paths):
        raise RuntimeError("429 quota exceeded")

    monkeypatch.setattr(rewrite, "_generate_text", raising_generate)
    import src.critique as critique

    def sloppy_provider(prompt):
        # Wrong timestamps, right count/texts -> should be retimed to our windows.
        return json.dumps([
            {"start": 0, "end": 99, "english_text": "first line"},
            {"start": 99, "end": 100, "english_text": "second line"},
        ])

    monkeypatch.setattr(critique, "build_providers", lambda env=None: [critique.Provider("groq", sloppy_provider)])
    from src.transcribe import Segment

    segs = [Segment(0, 2, "a"), Segment(2, 5, "b")]
    out = rewrite_script(segs, frames=[], api_key="k")
    assert [(s.start, s.end) for s in out] == [(0, 2), (2, 5)]
    assert out[1].english_text == "second line"


def test_metadata_title_truncated_to_100(monkeypatch):
    long_title = "x" * 150
    monkeypatch.setattr(
        rewrite,
        "_generate_text",
        lambda *a, **k: json.dumps({"title": long_title, "description": "d", "tags": ["a"]}),
    )
    from src.rewrite import ScriptSegment

    md = rewrite.make_metadata([ScriptSegment(0, 4, "hi")], api_key="k")
    assert len(md.title) <= 100
