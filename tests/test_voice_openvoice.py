import os

from src.voice import resolve_openvoice


def test_openvoice_disabled_by_default(monkeypatch):
    monkeypatch.delenv("OPENVOICE_ENABLED", raising=False)
    assert resolve_openvoice() is None


def test_openvoice_missing_install_returns_none(monkeypatch):
    monkeypatch.setenv("OPENVOICE_ENABLED", "1")
    monkeypatch.setenv("OPENVOICE_VENV_PY", r"C:\nonexistent\python.exe")
    assert resolve_openvoice() is None


def test_openvoice_resolves_when_installed(monkeypatch, tmp_path):
    py = tmp_path / "python.exe"
    worker = tmp_path / "synth_chunks.py"
    ref = tmp_path / "ref.mp3"
    for f in (py, worker, ref):
        f.write_bytes(b"x")
    monkeypatch.setenv("OPENVOICE_ENABLED", "1")
    monkeypatch.setenv("OPENVOICE_VENV_PY", str(py))
    monkeypatch.setenv("OPENVOICE_WORKER", str(worker))
    monkeypatch.setenv("OPENVOICE_REF", str(ref))
    assert resolve_openvoice() == (str(py), str(worker), str(ref))
