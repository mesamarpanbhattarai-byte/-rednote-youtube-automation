from src.mistakes import MistakeRegister, load_mistake_brief  # noqa: F401  (re-export for tests)


def test_record_increments_and_tracks_evidence(tmp_path):
    reg = MistakeRegister(path=tmp_path / "mistakes.json")
    reg.record("wrong_category", "Upload category 22 instead of Gaming 15", evidence="L1_W4MP-MO4 cat=22")
    reg.record("wrong_category", "Upload category 22 instead of Gaming 15", evidence="wFsXyvzRBP8 cat=22")
    m = reg.get("wrong_category")
    assert m.count == 2
    assert m.occurrences[0].evidence == "L1_W4MP-MO4 cat=22"
    assert not m.resolved


def test_blocking_at_threshold(tmp_path):
    reg = MistakeRegister(path=tmp_path / "mistakes.json", block_threshold=3)
    for _ in range(2):
        reg.record("yuv444_unplayable", "HQ render exported yuv444p players cannot open", evidence="preview-final.mp4")
    assert reg.blocking() == []
    reg.record("yuv444_unplayable", "HQ render exported yuv444p players cannot open", evidence="again")
    blocked = reg.blocking()
    assert [b.id for b in blocked] == ["yuv444_unplayable"]


def test_resolve_unblocks_but_keeps_history(tmp_path):
    reg = MistakeRegister(path=tmp_path / "mistakes.json", block_threshold=2)
    reg.record("weak_hook", "First-30 hook scored under 60", evidence="hook=40")
    reg.record("weak_hook", "First-30 hook scored under 60", evidence="hook=55")
    assert reg.blocking()
    reg.resolve("weak_hook", note="first30 agent fixed")
    assert reg.blocking() == []
    m = reg.get("weak_hook")
    assert m.resolved and m.count == 2  # history kept, never deleted silently


def test_brief_lists_repeat_mistakes_first(tmp_path):
    reg = MistakeRegister(path=tmp_path / "mistakes.json")
    reg.record("few_tags", "Fewer than 10 tags", evidence="8 tags")
    reg.record("few_tags", "Fewer than 10 tags", evidence="10 tags, 1 long-tail")
    reg.record("off_peak", "Uploaded outside winning hours", evidence="14:50 UTC")
    brief = reg.brief()
    assert "few_tags" in brief and "x2" in brief
    assert brief.index("few_tags") < brief.index("off_peak")  # worst first


def test_load_brief_missing_file_is_empty(tmp_path):
    reg = MistakeRegister(path=tmp_path / "nope.json")
    assert reg.brief() == ""
    assert load_mistake_brief(tmp_path / "nope.json") == ""


def test_persists_across_instances(tmp_path):
    p = tmp_path / "mistakes.json"
    MistakeRegister(path=p).record("title_over_60", "Title truncated on mobile", evidence="82 chars")
    assert MistakeRegister(path=p).get("title_over_60").count == 1
