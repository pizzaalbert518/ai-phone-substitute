from abc import ABC, abstractmethod
from pathlib import Path


class SpeechToText(ABC):
    @abstractmethod
    def transcribe_file(self, audio_path: Path) -> str:
        """Return transcribed text from a WAV/audio file."""
