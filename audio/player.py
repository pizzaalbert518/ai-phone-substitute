import tempfile
from pathlib import Path

import pygame


class AudioPlayer:
    def __init__(self) -> None:
        pygame.mixer.init()
        # Reuse one file so Windows doesn't lock a new temp path on each reply.
        self._playback_path = Path(tempfile.gettempdir()) / "voice_assistant_playback.mp3"

    def play_mp3_bytes(self, audio_bytes: bytes) -> None:
        self._playback_path.write_bytes(audio_bytes)

        pygame.mixer.music.load(str(self._playback_path))
        pygame.mixer.music.play()
        while pygame.mixer.music.get_busy():
            pygame.time.wait(100)

        pygame.mixer.music.stop()
        if hasattr(pygame.mixer.music, "unload"):
            pygame.mixer.music.unload()
