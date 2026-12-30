from src.editing_styles import STYLES, resolve_style, zoom_windows_for
from src.rewrite import ScriptSegment


def test_channel_defaults():
    assert resolve_style("main", "a roblox story") == "cinematic_realistic"
    assert resolve_style("ch2", "funny ranking fails") == "pop_ranking"
    assert resolve_style("ch3", "general video") == "cinematic_realistic"


def test_hints_override():
    assert resolve_style("ch3", "oddly satisfying asmr slime") == "satisfying_clean"
    assert resolve_style("ch2", "scary horror ghost story") == "horror_dark"
    assert resolve_style("main", "vampire horror in roblox town") == "horror_dark"


def test_every_style_has_recipe():
    for name, spec in STYLES.items():
        assert "eq=" in spec["preset"], name
        assert 0 < spec["exposure_target"] < 1
        assert spec["zoom_mode"] in ("hooks", "every", "none")
        assert spec["orig_gain"] == 0.0  # strict source mute (Dec 30)


def test_zoom_windows_modes():
    script = [ScriptSegment(i * 10, i * 10 + 5, f"line {i}") for i in range(6)]
    assert zoom_windows_for("satisfying_clean", script) == []
    assert len(zoom_windows_for("cinematic_realistic", script)) == 3
    assert len(zoom_windows_for("pop_ranking", script)) == 6
