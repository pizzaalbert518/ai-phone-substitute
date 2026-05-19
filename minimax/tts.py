from config import Settings
from minimax.client import MiniMaxAPIError, MiniMaxClient


class MiniMaxTTS:
    def __init__(self, client: MiniMaxClient, settings: Settings) -> None:
        self.client = client
        self.settings = settings

    def synthesize(self, text: str) -> bytes:
        payload = self.client.post_json(
            "/v1/t2a_v2",
            {
                "model": self.settings.tts_model,
                "text": text,
                "stream": False,
                "output_format": "hex",
                "language_boost": "auto",
                "voice_setting": {
                    "voice_id": self.settings.tts_voice_id,
                    "speed": 1.0,
                    "vol": 1.0,
                    "pitch": 0,
                },
                "audio_setting": {
                    "sample_rate": 32000,
                    "bitrate": 128000,
                    "format": "mp3",
                    "channel": 1,
                },
            },
        )

        audio_hex = payload.get("data", {}).get("audio")
        if not audio_hex:
            raise MiniMaxAPIError(f"TTS response missing audio data: {payload}", payload=payload)

        return bytes.fromhex(audio_hex)
