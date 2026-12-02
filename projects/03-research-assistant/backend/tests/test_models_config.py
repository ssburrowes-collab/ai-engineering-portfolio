from pathlib import Path

from research_assistant.config import load_settings
from research_assistant.models import ResearchRequest, ResearchReport


def test_load_settings_defaults(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_DEFAULT_MODEL", raising=False)
    settings = load_settings(repo_root=tmp_path)
    assert settings.default_model == "openai/gpt-4o-mini"
    assert settings.db_path == tmp_path / "projects" / "03-research-assistant" / "data" / "research.db"
    assert settings.eval_max_cost_usd == 0.25


def test_models_validation() -> None:
    req = ResearchRequest(topic="Compare SQLite FTS5 vs vector search")
    assert req.search_mode == "corpus"
    assert req.depth == "deep"
    rep = ResearchReport(executive_summary="Summary [1].")
    assert rep.insufficient_evidence is False
