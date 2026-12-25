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


def transcribe(video, model: str = "base") -> list[Segment]:
    from faster_whisper import WhisperModel

    wm = WhisperModel(model, device="cpu", compute_type="int8")
    segments, _info = wm.transcribe(str(video), vad_filter=True)
    return [Segment(start=float(s.start), end=float(s.end), text=s.text.strip()) for s in segments]
