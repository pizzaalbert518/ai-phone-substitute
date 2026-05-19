import os

from config import Settings
from minimax.client import MiniMaxClient
from minimax.tts import MiniMaxTTS
from tts.base import TextToSpeech
from tts.edge_tts_provider import EdgeTTS


def create_tts(settings: Settings, client: MiniMaxClient | None = None) -> TextToSpeech:
    provider = os.getenv("TTS_PROVIDER", "edge").strip().lower()

    if provider == "minimax":
        if client is None:
            client = MiniMaxClient(settings)
        print("Using MiniMax cloud TTS.")
        return MiniMaxTTS(client, settings)

    voice = os.getenv("EDGE_TTS_VOICE", "en-US-AriaNeural")
    print("Using free Edge TTS (no API key needed for speech output).")
    return EdgeTTS(voice=voice)
