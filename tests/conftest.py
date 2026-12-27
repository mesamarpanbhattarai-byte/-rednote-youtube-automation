import pytest


@pytest.fixture(autouse=True)
def _isolated_mistakes(tmp_path, monkeypatch):
    """Pipeline tests must never read/write the real mistakes.json."""
    monkeypatch.setenv("MISTAKES_PATH", str(tmp_path / "mistakes.json"))
