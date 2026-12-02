"""Configuration loader for the Research Assistant."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel


def find_repo_root(start: Path | None = None) -> Path:
    cur = (start or Path(__file__)).resolve()
    for parent in [cur, *cur.parents]:
        if (parent / "pyproject.toml").exists() and (parent / "packages").exists():
            return parent
    return Path.cwd()


class Settings(BaseModel):
    openrouter_api_key: str
    default_model: str
    db_path: Path
    dataset_dir: Path
    prompts_dir: Path
    frontend_dist_dir: Path
    eval_max_cost_usd: float


def load_settings(repo_root: Path | None = None) -> Settings:
    root = repo_root or find_repo_root()
    env_file = root / ".env"
    if env_file.exists():
        load_dotenv(env_file, override=False)

    project_dir = root / "projects" / "03-research-assistant"
    raw_db = os.getenv("RESEARCH_DB_PATH", "projects/03-research-assistant/data/research.db")
    db_path = Path(raw_db)
    if not db_path.is_absolute():
        db_path = root / db_path

    raw_model = (
        os.getenv("RESEARCH_DEFAULT_MODEL")
        or os.getenv("OPENROUTER_DEFAULT_MODEL")
        or "openai/gpt-4o-mini"
    ).strip()
    allowed_models = {
        "openai/gpt-4o-mini",
        "openai/gpt-4.1-mini",
        "google/gemini-2.5-flash-lite",
    }
    default_model = raw_model if raw_model in allowed_models else "openai/gpt-4o-mini"

    return Settings(
        openrouter_api_key=os.getenv("OPENROUTER_API_KEY", "").strip(),
        default_model=default_model,
        db_path=db_path,
        dataset_dir=project_dir / "dataset",
        prompts_dir=project_dir / "backend" / "prompts",
        frontend_dist_dir=project_dir / "frontend" / "dist",
        eval_max_cost_usd=float(os.getenv("EVAL_MAX_COST_USD", "0.25")),
    )
