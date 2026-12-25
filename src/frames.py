import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Frame:
    path: Path
    timestamp: float


def frame_timestamps(count: int, every_seconds: float) -> list[float]:
    return [i * every_seconds for i in range(max(0, count))]


def extract_frames(video, out_dir, every_seconds: float = 5.0) -> list[Frame]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-i", str(video),
        "-vf", f"fps=1/{every_seconds},scale=720:-1",
        str(out_dir / "frame-%04d.jpg"),
    ]
    subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=300)
    files = sorted(out_dir.glob("frame-*.jpg"))
    stamps = frame_timestamps(len(files), every_seconds)
    return [Frame(path=p, timestamp=t) for p, t in zip(files, stamps)]
