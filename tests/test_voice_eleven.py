import io
import json

from src.voice import FitDecision, _fetch_elevenlabs_mp3, _fetch_fish_mp3, apply_base_speed, build_segment_filter


def test_fetch_fish_mp3_request_shape():
    captured = {}

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_opener(req, timeout=None):
        captured["url"] = req.full_url
        captured["auth"] = req.get_header("Authorization")
        captured["body"] = json.loads(req.data.decode())
        return Resp(b"MP3DATA")

    out = _fetch_fish_mp3("Hello world", api_key="fish-test", reference_id="voice99", opener=fake_opener)
    assert out == b"MP3DATA"
    assert captured["url"] == "https://api.fish.audio/v1/tts"
    assert captured["auth"] == "Bearer fish-test"
    assert captured["body"]["reference_id"] == "voice99"
    assert captured["body"]["text"] == "Hello world"
    assert captured["body"]["format"] == "mp3"


def test_apply_base_speed_multiplies_factor():
    d = apply_base_speed(FitDecision(1.2, 0.0, 0.0), 1.3)
    assert abs(d.atempo_factor - 1.56) < 1e-9


def test_apply_base_speed_one_is_unchanged():
    d = apply_base_speed(FitDecision(1.1, 0.5, 0.0), 1.0)
    assert d.atempo_factor == 1.1 and d.pad_seconds == 0.5


def test_pitch_filter_included_when_raised():
    f = build_segment_filter(FitDecision(1.0, 0.0, 0.0), 10.0, pitch=1.12)
    assert "rubberband=pitch=1.12" in f


def test_no_pitch_filter_at_default():
    f = build_segment_filter(FitDecision(1.0, 0.0, 0.0), 10.0, pitch=1.0)
    assert "rubberband" not in f


def test_segment_filter_has_atempo_and_trim():
    f = build_segment_filter(FitDecision(1.1, 0.0, 0.0), 10.0, pitch=1.0)
    assert "atempo=1.1000" in f and "atrim" in f and "apad" in f


def test_segment_filter_never_trims_overflow_speech():
    # When speech still overruns its window after speed-up, keep it whole
    # (no atrim/apad) so sentences are never cut mid-word.
    f = build_segment_filter(FitDecision(1.35, 0.0, 2.5), 10.0, pitch=1.0)
    assert "atempo=1.3500" in f
    assert "atrim" not in f and "apad" not in f


def test_fetch_elevenlabs_mp3_request_shape():
    captured = {}

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_opener(req, timeout=None):
        captured["url"] = req.full_url
        captured["key"] = req.get_header("Xi-api-key")
        captured["body"] = json.loads(req.data.decode())
        return Resp(b"MP3DATA")

    out = _fetch_elevenlabs_mp3("Hello world", api_key="sk_test", voice_id="voice123", model_id="eleven_flash_v2_5", opener=fake_opener)
    assert out == b"MP3DATA"
    assert captured["url"].endswith("/v1/text-to-speech/voice123")
    assert captured["key"] == "sk_test"
    assert captured["body"]["model_id"] == "eleven_flash_v2_5"
    assert captured["body"]["text"] == "Hello world"
