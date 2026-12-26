from src.rewrite import Metadata
from src.seo import apply_seo_fixes, extract_keywords, score_seo


def _weak():
    return Metadata(
        title="What Happens When I Run My School for 24 Hours? Double Recess, Pizza Party and Total Chaos Everywhere",
        description="A student becomes principal.",
        tags=["roblox"],
    )


SCRIPT = "In this town I became principal for a day. Banned homework, double recess, pizza lunch, teachers panic, chaos everywhere in school."


def test_extract_keywords_sector_and_longtail():
    kw = extract_keywords(SCRIPT, style="roblox")
    assert "roblox" in kw
    assert "in this town roblox story" in kw
    assert any(len(k.split()) >= 3 for k in kw)  # long-tail present


def test_weak_metadata_scores_low():
    r = score_seo(_weak(), extract_keywords(SCRIPT))
    assert r["score"] < 60
    assert any("[TITLE]" in i for i in r["issues"])
    assert any("[TAGS]" in i for i in r["issues"])


def test_fixes_improve_score_without_losing_meaning():
    fixed, before, after = apply_seo_fixes(_weak(), SCRIPT, style="roblox")
    assert after["score"] > before["score"]
    assert len(fixed.title) <= 100
    assert "school" in fixed.title.lower()  # honest meaning kept
    assert after["primary_keyword"].lower() in " ".join(fixed.description.splitlines()[:2]).lower()
    assert 8 <= len(fixed.tags) <= 15
    assert "00:" in fixed.description  # chapters added
    assert "#" in fixed.description  # hashtags added


def test_good_metadata_keeps_high_score():
    md = Metadata(
        title="Roblox: In This Town I Banned Homework for a Day",
        description="In this town roblox story: I became principal and banned homework.\nChaos everywhere.\n\nChapters:\n00:00 The rule\n00:10 Chaos\n\n#roblox #shorts",
        tags=["roblox", "in this town roblox", "roblox principal story", "banned homework day",
              "roblox school chaos", "in this town story", "roblox shorts story", "double recess pizza",
              "funny roblox principal", "roblox storytime"],
    )
    r = score_seo(md, extract_keywords(SCRIPT))
    assert r["score"] >= 85
