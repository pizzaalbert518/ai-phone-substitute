from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf


class AudioRecorder:
    def __init__(self, sample_rate: int = 16000, channels: int = 1) -> None:
        self.sample_rate = sample_rate
        self.channels = channels
        self._frames: list[np.ndarray] = []
        self._stream: sd.InputStream | None = None

    def start(self) -> None:
        self._frames = []

        def callback(indata, frames, time_info, status) -> None:  # noqa: ARG001
            if status:
                print(f"Recording warning: {status}")
            self._frames.append(indata.copy())

        self._stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=self.channels,
            dtype="float32",
            callback=callback,
        )
        self._stream.start()
        print("Recording...")

    def stop(self) -> np.ndarray:
        if self._stream is None:
            raise RuntimeError("Recorder is not running.")

        self._stream.stop()
        self._stream.close()
        self._stream = None

        if not self._frames:
            raise RuntimeError("No audio captured.")

        audio = np.concatenate(self._frames, axis=0)
        print(f"Recorded {len(audio) / self.sample_rate:.1f}s of audio.")
        return audio

    def save_wav(self, audio: np.ndarray, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(path, audio, self.sample_rate, subtype="PCM_16")
        return path
