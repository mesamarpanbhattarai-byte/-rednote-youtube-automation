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
    groq_api_key: str | None = None
    groq_model: str = "openai/gpt-oss-120b"
    openrouter_api_key: str | None = None
    openrouter_model: str = "openrouter/free"
    nvidia_api_key: str | None = None
    nvidia_model: str = "nvidia/nemotron-3.5-lightning-30b-a3b"
    orcarouter_api_key: str | None = None
    orcarouter_base_url: str = "https://api.orcarouter.ai"
    orcarouter_model: str = "orcarouter/auto"
    freellm_api_key: str | None = None
    freellm_base_url: str = ""
    freellm_model: str = ""
    pitch_factor: float = 1.0
    speed_factor: float = 1.0
    cleanvoice_api_key: str | None = None
    fish_api_key: str | None = None
    fish_voice_id: str = ""
    fish_model: str = ""
    save_critique_report: object = None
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
            groq_api_key=os.environ.get("GROQ_API_KEY") or None,
            groq_model=os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b"),
            openrouter_api_key=os.environ.get("OPENROUTER_API_KEY") or None,
            openrouter_model=os.environ.get("OPENROUTER_MODEL", "openrouter/free"),
            nvidia_api_key=os.environ.get("NVIDIA_API_KEY") or None,
            nvidia_model=os.environ.get("NVIDIA_MODEL", "nvidia/nemotron-3.5-lightning-30b-a3b"),
            orcarouter_api_key=os.environ.get("ORCAROUTER_API_KEY") or None,
            orcarouter_base_url=os.environ.get("ORCAROUTER_BASE_URL", "https://api.orcarouter.ai"),
            orcarouter_model=os.environ.get("ORCAROUTER_MODEL", "orcarouter/auto"),
            freellm_api_key=os.environ.get("FREE_LLM_API_KEY") or None,
            freellm_base_url=os.environ.get("FREE_LLM_BASE_URL", ""),
            freellm_model=os.environ.get("FREE_LLM_MODEL", ""),
            pitch_factor=float(os.environ.get("TTS_PITCH_FACTOR", "1.0")),
            speed_factor=float(os.environ.get("TTS_SPEED_FACTOR", "1.0")),
            cleanvoice_api_key=os.environ.get("CLEANVOICE_API_KEY") or None,
            fish_api_key=os.environ.get("FISH_API_KEY") or None,
            fish_voice_id=os.environ.get("FISH_VOICE_ID", ""),
            fish_model=os.environ.get("FISH_MODEL", ""),
            tts_voice=os.environ.get("TTS_VOICE", cls.tts_voice.__class__ and "en-US-ChristopherNeural"),
            whisper_model=os.environ.get("WHISPER_MODEL", "base"),
            max_videos_per_run=int(os.environ.get("MAX_VIDEOS_PER_RUN", "1")),
        )


class ChannelNotConfigured(RuntimeError):
    pass


def settings_for_channel(base: "Settings", channel: str, env=None) -> "Settings":
    """Resolve per-channel Google credentials.

    Channel "main" uses the original GOOGLE_* secrets. Any other channel
    (e.g. "ch2") needs GOOGLE_CLIENT_ID_CH2 / GOOGLE_CLIENT_SECRET_CH2 /
    GOOGLE_REFRESH_TOKEN_CH2 in the environment (GitHub Secrets in cloud).
    All other providers (AI voices/critics) stay shared from base.
    """
    import dataclasses

    if not channel or channel == "main":
        return base
    e = os.environ if env is None else env
    suffix = channel.upper()
    cid = e.get(f"GOOGLE_CLIENT_ID_{suffix}")
    csecret = e.get(f"GOOGLE_CLIENT_SECRET_{suffix}")
    refresh = e.get(f"GOOGLE_REFRESH_TOKEN_{suffix}")
    if not (cid and csecret and refresh):
        raise ChannelNotConfigured(f"channel '{channel}' not configured: missing GOOGLE_*_{suffix} secrets")
    return dataclasses.replace(base, google_client_id=cid, google_client_secret=csecret, google_refresh_token=refresh)
