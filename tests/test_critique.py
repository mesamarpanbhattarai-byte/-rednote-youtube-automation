import json

from src.critique import Provider, aggregate, available_providers, critique_script, parse_critique_json
from src.rewrite import ScriptSegment, same_timing


def test_parse_critique_json():
    c = parse_critique_json('{"score": 72, "good": ["clear"], "bad": ["slow hook"], "fix": ["shorten intro"]}', "gemini")
    assert c.score == 72 and c.bad == ["slow hook"] and c.provider == "gemini"


def test_parse_critique_clamps_score():
    c = parse_critique_json('{"score": 250, "good": [], "bad": [], "fix": []}', "groq")
    assert c.score == 100


def test_aggregate_should_revise_below_80():
    a = aggregate([
        parse_critique_json('{"score": 60, "good": [], "bad": ["x"], "fix": ["y"]}', "gemini"),
        parse_critique_json('{"score": 80, "good": [], "bad": ["z"], "fix": ["w"]}', "groq"),
    ])
    assert a["avg_score"] == 70.0
    assert a["should_revise"] is True
    assert a["all_bad"] == ["x", "z"]


def test_aggregate_no_revise_when_scores_high():
    a = aggregate([parse_critique_json('{"score": 95, "good": ["g"], "bad": [], "fix": []}', "gemini")])
    assert a["should_revise"] is False


def test_available_providers_only_present_keys():
    names = available_providers({"GEMINI_API_KEY": "k", "GROQ_API_KEY": ""})
    assert names == ["gemini"]


def test_openai_chat_sends_browser_user_agent(monkeypatch):
    # Groq sits behind Cloudflare (error 1010) which blocks Python-urllib fingerprints.
    import src.critique as critique

    captured = {}

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"choices": [{"message": {"content": "hi"}}]}'

    def fake_urlopen(req, timeout=None):
        captured["ua"] = req.get_header("User-agent")
        return Resp()

    monkeypatch.setattr(critique.urllib.request, "urlopen", fake_urlopen)
    out = critique._openai_chat("k", "https://example.test/v1", "m", "prompt")
    assert out == "hi"
    assert captured["ua"] and "Mozilla" in captured["ua"]


def test_openai_chat_none_content_returns_empty_string(monkeypatch):
    import src.critique as critique

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"choices": [{"message": {"content": null, "reasoning_content": "thinking..."}}]}'

    monkeypatch.setattr(critique.urllib.request, "urlopen", lambda req, timeout=None: Resp())
    assert critique._openai_chat("k", "https://example.test/v1", "m", "prompt") == ""


def test_orcarouter_provider_uses_anthropic_endpoint(monkeypatch):
    import src.critique as critique

    captured = {}

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"content": [{"type": "text", "text": "hello from orca"}]}'

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["key"] = req.get_header("X-api-key")
        import json as _j

        captured["body"] = _j.loads(req.data.decode())
        return Resp()

    monkeypatch.setattr(critique.urllib.request, "urlopen", fake_urlopen)
    providers = critique.build_providers({"ORCAROUTER_API_KEY": "sk-orca-test"})
    assert [p.name for p in providers] == ["orcarouter"]
    out = providers[0].call("Say hi")
    assert out == "hello from orca"
    assert captured["url"] == "https://api.orcarouter.ai/v1/messages"
    assert captured["key"] == "sk-orca-test"
    assert captured["body"]["model"] == "orcarouter/auto"
    assert "orcarouter" in critique.available_providers({"ORCAROUTER_API_KEY": "x"})


def test_nvidia_provider_uses_integrate_endpoint(monkeypatch):
    import src.critique as critique

    captured = {}

    def fake_chat(api_key, base_url, model, prompt):
        captured.update(key=api_key, base=base_url, model=model)
        return '{"score": 88, "good": [], "bad": [], "fix": []}'

    monkeypatch.setattr(critique, "_openai_chat", fake_chat)
    providers = critique.build_providers({"NVIDIA_API_KEY": "nvapi-test"})
    assert [p.name for p in providers] == ["nvidia"]
    providers[0].call("prompt")
    assert captured["base"] == "https://integrate.api.nvidia.com/v1"
    assert captured["model"] == "nvidia/nemotron-3.5-lightning-30b-a3b"
    assert captured["key"] == "nvapi-test"
    assert "nvidia" in critique.available_providers({"NVIDIA_API_KEY": "x"})


def test_critique_prompt_is_strict_and_anti_sycophancy():
    captured = {}

    def fake(prompt):
        captured["prompt"] = prompt
        return '{"score": 40, "good": [], "bad": ["weak hook"], "fix": ["rewrite opening"]}'

    critique_script("script", "transcript", [Provider("test", fake)])
    p = captured["prompt"].lower()
    assert "49" in p and "cap" in p
    assert "quote" in p
    assert "do not praise" in p or "no praise" in p or "not here to please" in p


def test_critique_script_skips_failing_provider():
    def ok(prompt):
        return json.dumps({"score": 90, "good": ["g"], "bad": [], "fix": []})

    def boom(prompt):
        raise RuntimeError("quota")

    report = critique_script(
        "0-4: Hello",
        "transcript",
        [Provider("gemini", ok), Provider("groq", boom)],
    )
    assert report["providers"] == ["gemini"]
    assert report["avg_score"] == 90.0


def test_same_timing_requires_same_count_and_timestamps():
    a = [ScriptSegment(0, 4, "x"), ScriptSegment(4, 8, "y")]
    assert same_timing(a, [ScriptSegment(0, 4, "different"), ScriptSegment(4, 8, "words")])
    assert not same_timing(a, [ScriptSegment(0, 4, "only one")])
    assert not same_timing(a, [ScriptSegment(0, 5, "x"), ScriptSegment(4, 8, "y")])
