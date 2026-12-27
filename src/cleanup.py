"""Post-upload cleanup - free the laptop after every upload.

Deletes ONLY the files a finished video used: its download folder, staging
cache, frames and artifacts, all matched by note_id under work/ or
artifacts/. Hard safety guards refuse anything outside those roots, and
the important system files (src/, assets/, state/, presets/, .env,
links-keeper.json, mistakes.json, queue.txt) can never be targets.

Usage:
  python -m src.cleanup <note_id>            # dry-run: list what would go
  python -m src.cleanup <note_id> --execute  # delete for real
"""
import shutil
import sys
from pathlib import Path

WORK_ROOT = Path("work")
ARTIFACTS_ROOT = Path("artifacts")
PROTECTED = ("src", "assets", "state", "presets", "tests", ".github")


def _is_safe(path: Path) -> bool:
    p = path.resolve()
    work = (Path.cwd() / WORK_ROOT).resolve()
    arts = (Path.cwd() / ARTIFACTS_ROOT).resolve()
    if not (str(p).startswith(str(work)) or str(p).startswith(str(arts))):
        return False
    rel = p.relative_to(Path.cwd())
    return rel.parts[0] not in PROTECTED


def find_video_files(note_id: str, cache_dir: Path | None = None) -> list[Path]:
    """All deletable paths belonging to one uploaded video."""
    targets: list[Path] = []
    candidates = [WORK_ROOT / note_id]
    if cache_dir:
        candidates.append(Path(cache_dir))
    candidates += list(WORK_ROOT.glob(f"preview-{note_id[:8]}-cache"))
    candidates += [ARTIFACTS_ROOT / f"{note_id}.mp4", ARTIFACTS_ROOT / f"{note_id}.json"]
    for c in candidates:
        if c.exists() and _is_safe(c):
            targets.append(c)
    # de-dupe overlapping (cache inside work/<note> etc.)
    uniq: list[Path] = []
    seen: set[str] = set()
    for t in targets:
        key = str(t.resolve())
        if key not in seen:
            seen.add(key)
            uniq.append(t)
    return uniq


def _size_of(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def cleanup_video(note_id: str, cache_dir: Path | None = None, execute: bool = False) -> dict:
    targets = find_video_files(note_id, cache_dir)
    freed = sum(_size_of(t) for t in targets)
    deleted: list[str] = []
    if execute:
        for t in targets:
            if t.is_dir():
                shutil.rmtree(t, ignore_errors=True)
            elif t.exists():
                t.unlink(missing_ok=True)
            if not t.exists():
                deleted.append(str(t))
    return {
        "note_id": note_id,
        "targets": [str(t) for t in targets],
        "freed_bytes": freed,
        "freed_mb": round(freed / 1e6, 1),
        "executed": execute,
        "deleted": deleted,
    }


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__)
        return 2
    execute = "--execute" in argv
    note_id = next(a for a in argv if not a.startswith("--"))
    result = cleanup_video(note_id, execute=execute)
    print(f"{'DELETED' if execute else 'DRY-RUN'} [{note_id}] {result['freed_mb']} MB would be freed" if not execute
          else f"DELETED [{note_id}] freed {result['freed_mb']} MB")
    for t in result["targets"]:
        print(" -", t)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
