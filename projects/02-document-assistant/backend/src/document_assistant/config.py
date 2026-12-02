"""Configuration loader for the Hybrid RAG document assistant."""

import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel


def find_repo_root(start: Path | None = None) -> Path:
    """Locate the ai-engineering-portfolio repository root."""
    cur = (start or Path(__file__)).resolve()
    for parent in [cur, *cur.parents]:
        if (parent / "pyproject.toml").exists() and (parent / "packages").exists():
            return parent
    return Path.cwd()


class Settings(BaseModel):
    """Runtime paths and OpenRouter settings."""

    openrouter_api_key: str
    default_model: str
    embedding_model: str
    db_path: Path
    uploads_dir: Path
    dataset_dir: Path
    prompts_dir: Path
    frontend_dist_dir: Path
    eval_max_cost_usd: float


def load_settings(repo_root: Path | None = None) -> Settings:
    """Load settings from the repository .env file and environment variables."""
    root = repo_root or find_repo_root()
    env_file = root / ".env"
    if env_file.exists():
        load_dotenv(env_file, override=False)

    project_dir = root / "projects" / "02-document-assistant"
    raw_db = os.getenv("RAG_DB_PATH", "projects/02-document-assistant/data/rag.db")
    db_path = Path(raw_db)
    if not db_path.is_absolute():
        db_path = root / db_path

    return Settings(
        openrouter_api_key=os.getenv("OPENROUTER_API_KEY", "").strip(),
        default_model=os.getenv("OPENROUTER_DEFAULT_MODEL", "google/gemini-2.5-flash").strip(),
        embedding_model=os.getenv("OPENROUTER_EMBEDDING_MODEL", "openai/text-embedding-3-small").strip(),
        db_path=db_path,
        uploads_dir=project_dir / "data" / "uploads",
        dataset_dir=project_dir / "dataset",
        prompts_dir=project_dir / "backend" / "prompts",
        frontend_dist_dir=project_dir / "frontend" / "dist",
        eval_max_cost_usd=float(os.getenv("EVAL_MAX_COST_USD", "0.25")),
    )
