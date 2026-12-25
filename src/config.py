import os
from dataclasses import dataclass


class ConfigError(Exception):
    pass


@dataclass
class Settings:
    gemini_api_key: str
    google_client_id: str
    google_client_secret: str
    google_refresh_token: str
    rednote_cookie: str | None = None
    rednote_api_base: str = "https://rednote-api-nzkldq.fly.dev"
    gemini_model: str = "gemini-flash-latest"
    tts_voice: str = "en-US-ChristopherNeural"
    whisper_model: str = "base"
    max_videos_per_run: int = 1

    @classmethod
    def from_env(cls) -> "Settings":
        required = {
            "GEMINI_API_KEY": os.environ.get("GEMINI_API_KEY"),
            "GOOGLE_CLIENT_ID": os.environ.get("GOOGLE_CLIENT_ID"),
            "GOOGLE_CLIENT_SECRET": os.environ.get("GOOGLE_CLIENT_SECRET"),
            "GOOGLE_REFRESH_TOKEN": os.environ.get("GOOGLE_REFRESH_TOKEN"),
        }
        for name, value in required.items():
            if not value:
                raise ConfigError(f"Missing required environment variable: {name}")
        return cls(
            gemini_api_key=required["GEMINI_API_KEY"],
            google_client_id=required["GOOGLE_CLIENT_ID"],
            google_client_secret=required["GOOGLE_CLIENT_SECRET"],
            google_refresh_token=required["GOOGLE_REFRESH_TOKEN"],
            rednote_cookie=os.environ.get("REDNOTE_COOKIE") or None,
            rednote_api_base=os.environ.get("REDNOTE_API_BASE", "https://rednote-api-nzkldq.fly.dev"),
            gemini_model=os.environ.get("GEMINI_MODEL", "gemini-flash-latest"),
            tts_voice=os.environ.get("TTS_VOICE", cls.tts_voice.__class__ and "en-US-ChristopherNeural"),
            whisper_model=os.environ.get("WHISPER_MODEL", "base"),
            max_videos_per_run=int(os.environ.get("MAX_VIDEOS_PER_RUN", "1")),
        )
