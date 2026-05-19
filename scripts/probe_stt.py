"""Probe MiniMax API for STT-related endpoints. Run: python scripts/probe_stt.py"""
import os

import requests
from dotenv import load_dotenv

load_dotenv()
key = os.getenv("MINIMAX_API_KEY", "")
base = os.getenv("MINIMAX_API_BASE", "https://api.minimax.io").rstrip("/")
headers = {"Authorization": f"Bearer {key}"}

paths = [
    "/v1/stt/create",
    "/v1/stt",
    "/v1/asr",
    "/v1/speech/stt",
    "/v1/audio/transcriptions",
    "/v1/speech_to_text",
    "/v1/speech/asr",
    "/v1/speech-recognition",
    "/v1/voice/asr",
    "/v1/a2t",
    "/v1/speech/a2t",
]

for path in paths:
    for method in ("GET", "POST"):
        try:
            r = requests.request(method, f"{base}{path}", headers=headers, timeout=15)
        except requests.RequestException as exc:
            print(f"{method} {path} -> ERROR {exc}")
            continue
        if r.status_code != 404:
            snippet = r.text[:150].replace("\n", " ")
            print(f"{method} {path} -> {r.status_code} {snippet}")
