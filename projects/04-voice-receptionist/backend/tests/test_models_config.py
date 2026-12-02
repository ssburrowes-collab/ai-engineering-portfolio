from pathlib import Path
import pytest

from voice_receptionist.config import load_settings
from voice_receptionist.models import TurnRequest


def test_load_settings_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("OPENROUTER_DEFAULT_MODEL", "google/gemini-2.5-flash")
    settings = load_settings(repo_root=tmp_path)
    assert settings.default_model == "openai/gpt-4o-mini"
    assert settings.db_path == tmp_path / "projects" / "04-voice-receptionist" / "data" / "receptionist.db"


def test_turn_request_rejects_blank_text() -> None:
    with pytest.raises(ValueError):
        TurnRequest(user_text="   ")
    req = TurnRequest(user_text="  I need a dental cleaning tomorrow  ")
    assert req.user_text == "I need a dental cleaning tomorrow"
