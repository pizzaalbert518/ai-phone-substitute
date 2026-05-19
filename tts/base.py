from abc import ABC, abstractmethod


class TextToSpeech(ABC):
    @abstractmethod
    def synthesize(self, text: str) -> bytes:
        """Return MP3 audio bytes for the given text."""
