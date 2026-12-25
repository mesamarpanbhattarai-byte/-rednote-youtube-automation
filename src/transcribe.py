import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Segment:
    start: float
    end: float
    text: str

    def to_dict(self) -> dict:
        return {"start": self.start, "end": self.end, "text": self.text}


def has_speech(segments) -> bool:
    return any(s.text.strip() for s in segments)


def _load_model(name: str):
    from faster_whisper import WhisperModel

    return WhisperModel(name, device="cpu", compute_type="int8")


def _decode_with_ffmpeg(video):
    """Decode to 16kHz mono float32 via ffmpeg.

    Bypasses faster-whisper's PyAV decoding, which breaks when the installed
    `av` version's API differs from what faster-whisper expects.
    """
    import numpy as np

    result = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(video), "-f", "f32le", "-ac", "1", "-ar", "16000", "-"],
        capture_output=True,
        check=True,
    )
    return np.frombuffer(result.stdout, dtype=np.float32).copy()


def transcribe(video, model: str = "base") -> list[Segment]:
    wm = _load_model(model)
    audio = _decode_with_ffmpeg(video)
    segments, _info = wm.transcribe(audio, vad_filter=True)
    return [Segment(start=float(s.start), end=float(s.end), text=s.text.strip()) for s in segments]
