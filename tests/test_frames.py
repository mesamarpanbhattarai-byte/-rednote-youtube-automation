from src.frames import frame_timestamps


def test_frame_timestamps():
    assert frame_timestamps(4, 5.0) == [0.0, 5.0, 10.0, 15.0]


def test_frame_timestamps_zero_count():
    assert frame_timestamps(0, 5.0) == []
