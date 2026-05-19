import asyncio
import io

from tts.base import TextToSpeech


class EdgeTTS(TextToSpeech):
    """
    Free text-to-speech using Microsoft Edge neural voices.
    Requires internet but no API key. Works on Windows and Raspberry Pi.
    """

    def __init__(self, voice: str = "en-US-AriaNeural") -> None:
        self.voice = voice

    def synthesize(self, text: str) -> bytes:
        return asyncio.run(self._synthesize_async(text))

    async def _synthesize_async(self, text: str) -> bytes:
        import edge_tts

        communicate = edge_tts.Communicate(text, self.voice)
        buffer = io.BytesIO()
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                buffer.write(chunk["data"])
        audio = buffer.getvalue()
        if not audio:
            raise RuntimeError("Edge TTS returned no audio.")
        return audio
