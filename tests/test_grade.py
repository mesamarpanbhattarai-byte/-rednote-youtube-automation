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


def test_command_maps_only_narration_audio():
    cmd = build_command(Path("in.mp4"), Path("voice.mp3"), Path("out.mp4"), PRESET)
    s = " ".join(cmd)
    assert "-map 0:v" in s and "-map 1:a" in s and "-shortest" in s
    assert "720:1280" in s
