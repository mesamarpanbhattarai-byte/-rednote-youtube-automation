import os

from src.cleanup import cleanup_video, find_video_files, sweep_uploaded


def _make_note_tree(root):
    note = "abc123note"
    d = root / "work" / note
    (d / "frames").mkdir(parents=True)
    (d / "video.mp4").write_bytes(b"x" * 1000)
    (d / "frames" / "f1.jpg").write_bytes(b"y" * 500)
    cache = root / "work" / f"preview-{note[:8]}-cache"
    cache.mkdir(parents=True)
    (cache / "preview-final.mp4").write_bytes(b"z" * 2000)
    return note, cache


def test_dry_run_lists_but_keeps(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    note, cache = _make_note_tree(tmp_path)
    result = cleanup_video(note, cache_dir=cache, execute=False)
    assert result["freed_bytes"] > 0
    assert (tmp_path / "work" / note / "video.mp4").exists()


def test_execute_deletes_only_that_video(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    note, cache = _make_note_tree(tmp_path)
    # important system files that must survive
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "keep.py").write_text("keep")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "numbers.mp3").write_bytes(b"song")
    (tmp_path / "links-keeper.json").write_text("{}")
    other = tmp_path / "work" / "othernote"
    other.mkdir()
    (other / "video.mp4").write_bytes(b"o" * 10)

    result = cleanup_video(note, cache_dir=cache, execute=True)
    assert not (tmp_path / "work" / note).exists()
    assert not cache.exists()
    assert (tmp_path / "src" / "keep.py").exists()
    assert (tmp_path / "assets" / "numbers.mp3").exists()
    assert (tmp_path / "links-keeper.json").exists()
    assert (other / "video.mp4").exists()
    assert result["executed"] and len(result["deleted"]) >= 2


def test_sweep_only_uploaded_never_queued(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    note, cache = _make_note_tree(tmp_path)
    keeper = {
        "links": {
            note: {"note_id": note, "status": "uploaded"},
            "queued1": {"note_id": "queued1", "status": "provided"},
        }
    }
    import json

    (tmp_path / "links-keeper.json").write_text(json.dumps(keeper), encoding="utf-8")
    qd = tmp_path / "work" / "queued1"
    qd.mkdir()
    (qd / "video.mp4").write_bytes(b"q")
    result = sweep_uploaded(execute=True)
    assert result["swept"] == 1
    assert not (tmp_path / "work" / note).exists()
    assert (qd / "video.mp4").exists()  # still in queue -> untouched


def test_never_targets_outside_work(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "x.txt").write_text("x")
    targets = find_video_files("x", cache_dir=outside)
    assert all("outside" not in str(t) for t in targets)
