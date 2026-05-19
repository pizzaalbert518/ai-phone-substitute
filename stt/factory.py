import os

from config import Settings
from minimax.client import MiniMaxClient
from minimax.stt import MiniMaxSTT
from stt.base import SpeechToText
from stt.whisper_stt import WhisperSTT


def create_stt(settings: Settings, client: MiniMaxClient | None = None) -> SpeechToText:
    provider = os.getenv("STT_PROVIDER", "whisper").strip().lower()

    if provider == "minimax":
        if client is None:
            client = MiniMaxClient(settings)
        print("Using MiniMax cloud STT.")
        return MiniMaxSTT(client, settings)

    model = os.getenv("WHISPER_MODEL", "base")
    device = os.getenv("WHISPER_DEVICE", "cpu")
    print("Using local Whisper STT (MiniMax has no public STT API on api.minimax.io).")
    return WhisperSTT(model_size=model, device=device)
