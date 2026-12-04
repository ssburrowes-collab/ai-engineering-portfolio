"""Microsoft Neural TTS via edge-tts ($0.00 cost, zero API keys)."""

from __future__ import annotations

import edge_tts
from pydantic import BaseModel, Field, field_validator

DEFAULT_VOICE = "en-US-AvaMultilingualNeural"

SUPPORTED_VOICES: list[dict[str, str]] = [
    {"id": "en-US-AvaMultilingualNeural", "label": "Ava Neural (US, Warm)"},
    {"id": "en-US-AriaNeural", "label": "Aria Neural (US, Conversational)"},
    {"id": "en-US-AndrewMultilingualNeural", "label": "Andrew Neural (US, Male)"},
    {"id": "en-GB-SoniaNeural", "label": "Sonia Neural (UK, Clear)"},
]

VOICE_MAP: dict[str, dict[str, str]] = {v["id"]: v for v in SUPPORTED_VOICES}


class TTSError(RuntimeError):
    """Raised when neural speech synthesis fails."""


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1500)
    voice: str = DEFAULT_VOICE

    @field_validator("text")
    @classmethod
    def strip_text(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("text must not be blank")
        return cleaned


async def synthesize_speech_mp3(text: str, voice: str = DEFAULT_VOICE) -> bytes:
    """Synthesize natural neural speech as MP3 bytes using edge-tts."""
    if voice not in VOICE_MAP:
        raise ValueError(f"Unsupported voice '{voice}'. Allowed: {', '.join(VOICE_MAP)}.")
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("text must not be blank")

    try:
        communicate = edge_tts.Communicate(cleaned, voice)
        audio = bytearray()
        async for chunk in communicate.stream():
            if chunk.get("type") == "audio":
                data = chunk.get("data")
                if isinstance(data, (bytes, bytearray)):
                    audio.extend(data)
    except Exception as exc:
        raise TTSError(f"Neural TTS synthesis failed: {type(exc).__name__}: {exc}") from exc

    if not audio:
        raise TTSError("Neural TTS returned empty audio.")
    return bytes(audio)
