import time
from pathlib import Path

from config import Settings
from minimax.client import MiniMaxAPIError, MiniMaxClient


class MiniMaxSTT:
    """
    Async speech-to-text via MiniMax STT API.

    Flow: POST /v1/stt/create -> generation_id -> poll GET /v1/stt/{id}
    """

    def __init__(self, client: MiniMaxClient, settings: Settings) -> None:
        self.client = client
        self.settings = settings

    def transcribe_file(self, audio_path: Path) -> str:
        generation_id = self._submit(audio_path)
        return self._poll_until_done(generation_id)

    def _submit(self, audio_path: Path) -> str:
        audio_bytes = audio_path.read_bytes()
        payload = self.client.post_multipart(
            "/v1/stt/create",
            data={"model": self.settings.stt_model},
            files={
                "audio": (audio_path.name, audio_bytes, "audio/wav"),
            },
        )

        generation_id = payload.get("generation_id") or payload.get("task_id")
        if not generation_id:
            raise MiniMaxAPIError(
                f"STT create response missing generation_id: {payload}",
                payload=payload,
            )

        print(f"STT job submitted: {generation_id}")
        return str(generation_id)

    def _poll_until_done(self, generation_id: str) -> str:
        deadline = time.time() + self.settings.stt_poll_timeout

        while time.time() < deadline:
            result = self.client.get_json(f"/v1/stt/{generation_id}")
            status = (result.get("status") or "").lower()

            if status in {"waiting", "active", "processing", "queued", "pending"}:
                print("Transcribing...")
                time.sleep(self.settings.stt_poll_interval)
                continue

            if status in {"succeeded", "success", "completed", "done"}:
                return self._extract_transcript(result)

            if status in {"failed", "error", "expired"}:
                raise MiniMaxAPIError(
                    f"STT job failed with status '{status}': {result}",
                    payload=result,
                )

            # Unknown status — keep polling briefly in case API wording changes.
            print(f"STT status: {status or 'unknown'}")
            time.sleep(self.settings.stt_poll_interval)

        raise MiniMaxAPIError(
            f"STT timed out after {self.settings.stt_poll_timeout}s (job {generation_id})"
        )

    @staticmethod
    def _extract_transcript(result: dict) -> str:
        # Documented nested shape (Deepgram/Whisper-style).
        try:
            transcript = (
                result["result"]["results"]["channels"][0]["alternatives"][0]["transcript"]
            )
            if transcript and transcript.strip():
                return transcript.strip()
        except (KeyError, IndexError, TypeError):
            pass

        # Fallback keys if response shape differs.
        for key in ("text", "transcript", "transcription"):
            value = result.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()

        nested = result.get("result")
        if isinstance(nested, dict):
            for key in ("text", "transcript", "transcription"):
                value = nested.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()

        raise MiniMaxAPIError(
            f"Could not parse transcript from STT response: {result}",
            payload=result,
        )
