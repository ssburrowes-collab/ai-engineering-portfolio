import asyncio
import pytest

from voice_receptionist import tts


class _FakeCommunicate:
    def __init__(self, text: str, voice: str) -> None:
        self.text = text
        self.voice = voice

    async def stream(self):
        yield {"type": "audio", "data": b"ID3fake-mp3-bytes"}
        yield {"type": "WordBoundary", "text": "hi"}


def test_tts_request_rejects_blank_text() -> None:
    with pytest.raises(ValueError):
        tts.TTSRequest(text="   ")


def test_synthesize_speech_mp3_rejects_unknown_voice() -> None:
    with pytest.raises(ValueError):
        asyncio.run(tts.synthesize_speech_mp3("Hello", voice="unknown-voice"))


def test_synthesize_speech_mp3_returns_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tts.edge_tts, "Communicate", _FakeCommunicate)
    audio = asyncio.run(tts.synthesize_speech_mp3("Welcome to Harborview Dental Clinic."))
    assert audio == b"ID3fake-mp3-bytes"
