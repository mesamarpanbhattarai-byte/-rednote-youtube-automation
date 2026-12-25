from src.archive import archive_to_terabox


def test_archive_unconfigured_is_best_effort(tmp_path, monkeypatch):
    monkeypatch.delenv("TERABOX_COOKIE", raising=False)
    result = archive_to_terabox(tmp_path / "v.mp4", cookie=None)
    assert result.ok is False
    assert "artifact" in result.detail.lower() or "manual" in result.detail.lower()


def test_archive_never_raises(tmp_path):
    result = archive_to_terabox(tmp_path / "missing.mp4", cookie="session=x")
    assert result.ok is False
