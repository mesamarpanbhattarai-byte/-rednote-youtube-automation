from pathlib import Path

import pytest

from src.grade import PresetError, build_command, build_filterchain

PRESET = "eq=contrast=1.05:saturation=1.15\nunsharp=5:5:0.8\n# comment\n"


def test_filterchain_joins_tokens_in_order():
    chain = build_filterchain(PRESET)
    assert chain.startswith("eq=")
    assert "unsharp=" in chain
    assert "#" not in chain


def test_unknown_filter_raises():
    with pytest.raises(PresetError):
        build_filterchain("definitely_not_a_filter=1")


def test_default_preset_zoom_crops_edges():
    preset = Path("presets/grade.txt").read_text(encoding="utf-8")
    chain = build_filterchain(preset)
    assert chain.startswith("crop=")
    assert "iw*0.94" in chain  # Cinematic Clean: gentle 6% zoom-crop
    cmd = build_command(Path("in.mp4"), Path("voice.mp3"), Path("out.mp4"), preset)
    vf = cmd[cmd.index("-vf") + 1]
    assert vf.index("crop=") < vf.index("scale=2160:3840")


def test_command_maps_only_narration_audio():
    cmd = build_command(Path("in.mp4"), Path("voice.mp3"), Path("out.mp4"), PRESET)
    s = " ".join(cmd)
    assert "-map 0:v" in s and "-map 1:a" in s and "-shortest" in s
    assert "2160:3840" in s
