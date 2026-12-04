import importlib.util
from pathlib import Path
import pytest

from eval_platform import cli
from eval_platform.config import Settings
from eval_platform.experiments import run_prompt_ab_eval
from eval_platform.registry import EvalRegistry


def _load_gen():
    path = Path(__file__).resolve().parents[2] / "dataset" / "generate_dataset.py"
    spec = importlib.util.spec_from_file_location("generate_dataset", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_prompt_ab_v2_beats_v1_and_gate_passes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ds_dir = tmp_path / "dataset"
    _load_gen().generate_dataset(ds_dir, seed=42)

    settings = Settings(
        repo_root=tmp_path,
        openrouter_api_key="",
        default_model="openai/gpt-4o-mini",
        db_path=tmp_path / "eval_platform.db",
        dataset_dir=ds_dir,
        prompts_dir=Path(__file__).resolve().parents[1] / "prompts",
        frontend_dist_dir=tmp_path / "dist",
        eval_max_cost_usd=0.25,
    )

    r_v1 = run_prompt_ab_eval(settings, model="openai/gpt-4o-mini", prompt_version="v1_naive", mode="mock")
    r_v2 = run_prompt_ab_eval(settings, model="openai/gpt-4o-mini", prompt_version="v2_structured", mode="mock")
    assert r_v1.summary.case_count == 10
    assert r_v2.summary.passed_count == 10
    assert r_v2.summary.mean_score > r_v1.summary.mean_score

    reg = EvalRegistry(settings)
    overview = reg.list_overview()
    assert len(overview) == 5
    p5 = [o for o in overview if o.project_id == "05-eval-platform"][0]
    assert p5.run_count == 2

    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    assert cli.main(["gate", "--project", "05-eval-platform", "--baseline", r_v1.summary.run_id, "--candidate", r_v2.summary.run_id]) == 0
    # Reversing (v2 baseline -> v1 candidate) must fail the regression gate with exit code 2
    assert cli.main(["gate", "--project", "05-eval-platform", "--baseline", r_v2.summary.run_id, "--candidate", r_v1.summary.run_id]) == 2
    assert cli.main(["eval", "--mode", "live"]) == 1
