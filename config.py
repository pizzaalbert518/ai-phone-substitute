import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    api_key: str
    api_base: str
    chat_model: str
    tts_model: str
    tts_voice_id: str
    stt_model: str
    sample_rate: int = 16000
    stt_poll_interval: float = 2.0
    stt_poll_timeout: float = 120.0
    memory_dir: str = "memory"
    memory_max_chars: int = 6000
    memory_max_turns: int = 40
    timezone: str | None = None
    alarm_poll_seconds: float = 1.0


def load_settings() -> Settings:
    api_key = os.getenv("MINIMAX_API_KEY", "").strip()
    if not api_key:
        raise ValueError(
            "MINIMAX_API_KEY is not set. Copy .env.example to .env and add your key."
        )

    return Settings(
        api_key=api_key,
        api_base=os.getenv("MINIMAX_API_BASE", "https://api.minimax.io").rstrip("/"),
        chat_model=os.getenv("MINIMAX_CHAT_MODEL", "MiniMax-M2.7"),
        tts_model=os.getenv("MINIMAX_TTS_MODEL", "speech-2.8-turbo"),
        tts_voice_id=os.getenv("MINIMAX_TTS_VOICE_ID", "English_expressive_narrator"),
        stt_model=os.getenv("MINIMAX_STT_MODEL", "#g1_whisper-large"),
        memory_dir=os.getenv("MEMORY_DIR", "memory"),
        memory_max_chars=int(os.getenv("MEMORY_MAX_CHARS", "6000")),
        memory_max_turns=int(os.getenv("MEMORY_MAX_TURNS", "40")),
        timezone=os.getenv("TIMEZONE", "").strip() or None,
        alarm_poll_seconds=float(os.getenv("ALARM_POLL_SECONDS", "1.0")),
    )
