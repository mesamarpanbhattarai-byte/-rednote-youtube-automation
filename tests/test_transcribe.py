from src.transcribe import Segment, has_speech


def test_has_speech_true_for_real_text():
    assert has_speech([Segment(0.0, 2.0, "你好世界")])


def test_has_speech_false_for_empty_and_whitespace():
    assert not has_speech([])
    assert not has_speech([Segment(0.0, 2.0, "  ")])


def test_segment_to_dict_roundtrip_shape():
    assert Segment(1.5, 3.0, "hello").to_dict() == {"start": 1.5, "end": 3.0, "text": "hello"}
