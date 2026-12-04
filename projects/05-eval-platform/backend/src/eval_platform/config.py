"""Configuration loader for the Evaluation Platform."""

from __future__ import annotations

import math
import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel

from eval_platform.graders import MODEL_MAP

ALLOWED_MODELS = set(MODEL_MAP.keys())


def find_repo_root(start: Path | None = None) -> Path:
    cur = (start or Path(__file__)).resolve()
    for parent in [cur, *cur.parents]:
        if (parent / "pyproject.toml").exists() and (parent / "packages").exists():
            return parent
    return Path.cwd()


def _parse_non_negative_float(raw: str | None, default: float) -> float:
    if raw is None or not raw.strip():
        return default
    try:
        val = float(raw.strip())
    except ValueError:
        return default
    if not math.isfinite(val) or val < 0.0:
        return default
    return val


class Settings(BaseModel):
    repo_root: Path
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

    project_dir = root / "projects" / "05-eval-platform"
    raw_db = os.getenv("EVAL_PLATFORM_DB_PATH", "projects/05-eval-platform/data/eval_platform.db")
    db_path = Path(raw_db)
    if not db_path.is_absolute():
        db_path = root / db_path

    raw_model = (
        os.getenv("EVAL_PLATFORM_DEFAULT_MODEL")
        or os.getenv("OPENROUTER_DEFAULT_MODEL")
        or "openai/gpt-4o-mini"
    ).strip()
    default_model = raw_model if raw_model in ALLOWED_MODELS else "openai/gpt-4o-mini"

    return Settings(
        repo_root=root,
        openrouter_api_key=os.getenv("OPENROUTER_API_KEY", "").strip(),
        default_model=default_model,
        db_path=db_path,
        dataset_dir=project_dir / "dataset",
        prompts_dir=project_dir / "backend" / "prompts",
        frontend_dist_dir=project_dir / "frontend" / "dist",
        eval_max_cost_usd=_parse_non_negative_float(os.getenv("EVAL_MAX_COST_USD"), 0.25),
    )
