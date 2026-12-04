from pathlib import Path
import pytest

from eval_platform.config import load_settings
from eval_platform.models import GatePolicy


def test_load_settings_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("OPENROUTER_DEFAULT_MODEL", "retired/model")
    s = load_settings(repo_root=tmp_path)
    assert s.default_model == "openai/gpt-4o-mini"
    assert s.db_path == tmp_path / "projects" / "05-eval-platform" / "data" / "eval_platform.db"


def test_gate_policy_defaults() -> None:
    p = GatePolicy()
    assert p.min_pass_rate == 0.80
    assert p.max_score_drop == 0.05
