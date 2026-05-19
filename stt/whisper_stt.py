from pathlib import Path

from stt.base import SpeechToText


class WhisperSTT(SpeechToText):
    """Local speech-to-text using faster-whisper (runs on your PC / Pi)."""

    def __init__(self, model_size: str = "base", device: str = "cpu") -> None:
        from faster_whisper import WhisperModel

        compute_type = "int8" if device == "cpu" else "float16"
        print(f"Loading Whisper model '{model_size}' (first run downloads weights)...")
        self._model = WhisperModel(model_size, device=device, compute_type=compute_type)

    def transcribe_file(self, audio_path: Path) -> str:
        segments, _info = self._model.transcribe(
            str(audio_path),
            beam_size=5,
            vad_filter=True,
        )
        text = " ".join(segment.text.strip() for segment in segments).strip()
        return text
