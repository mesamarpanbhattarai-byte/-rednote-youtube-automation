import json

from src.critique import Provider
from src.research import OFFICIAL_PRINCIPLES, build_research_prompt, parse_proposal_json, research_metadata
from src.rewrite import ScriptSegment


def test_official_principles_cover_algorithm_signals():
    joined = " ".join(OFFICIAL_PRINCIPLES).lower()
    assert "retention" in joined
    assert "satisfaction" in joined
    assert "relevance" in joined


def test_parse_proposal_normalizes_hashtags():
    p = parse_proposal_json(json.dumps({
        "title": "Principal for a Day",
        "description": "Fun story",
        "tags": ["roblox", "school"],
        "hashtags": ["roblox", "#principal", "ROBLOX", "school", "funny", "story", "extra1", "extra2"],
    }))
    assert p.hashtags == ["#roblox", "#principal", "#school", "#funny", "#story"]


def test_research_prompt_includes_principles_and_limits():
    prompt = build_research_prompt("hello script")
    assert "60" in prompt
    assert "hashtag" in prompt.lower()


def test_research_metadata_synthesizes_best_proposals():
    calls = {"n": 0}

    def proposer(prompt):
        calls["n"] += 1
        if "SYNTHESIZE" in prompt:
            return json.dumps({
                "title": "Synthesized Title Wins",
                "description": "Best description from both.",
                "tags": ["roblox principal", "school story"],
                "hashtags": ["roblox"],
            })
        return json.dumps({
            "title": f"Proposal {calls['n']}",
            "description": "Draft description.",
            "tags": ["roblox"],
            "hashtags": ["#roblox"],
        })

    providers = [Provider("groq", proposer), Provider("nvidia", proposer)]
    script = [ScriptSegment(0, 4, "I became principal for one day")]
    md, report = research_metadata(script, providers)
    assert md.title == "Synthesized Title Wins"
    assert "#roblox" in md.description
    assert len(report["proposals"]) == 2


def test_research_metadata_falls_back_to_first_proposal():
    def bad_synth(prompt):
        if "SYNTHESIZE" in prompt:
            return "not json"
        return json.dumps({"title": "Only Proposal", "description": "d", "tags": [], "hashtags": []})

    md, _ = research_metadata([ScriptSegment(0, 4, "x")], [Provider("groq", bad_synth)])
    assert md.title == "Only Proposal"
