import pytest

from src.config import ConfigError, Settings


def test_from_env_requires_gemini_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ConfigError, match="GEMINI_API_KEY"):
        Settings.from_env()


def test_from_env_defaults(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "cs")
    monkeypatch.setenv("GOOGLE_REFRESH_TOKEN", "rt")
    monkeypatch.delenv("REDNOTE_COOKIE", raising=False)
    s = Settings.from_env()
    assert s.rednote_cookie is None
    assert s.tts_voice == "en-US-ChristopherNeural"
    assert s.max_videos_per_run == 1
    assert s.whisper_model == "base"
