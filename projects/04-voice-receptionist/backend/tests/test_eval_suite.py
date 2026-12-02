import importlib.util
import json
from pathlib import Path
import pytest

from eval_harness import EvalStore

from voice_receptionist import cli
from voice_receptionist.config import Settings
from voice_receptionist.eval_suite import (
    load_golden_scenarios,
    run_receptionist_eval,
    score_dialog_outcome,
)


def _load_generator():
    path = Path(__file__).resolve().parents[2] / "dataset" / "generate_scenarios.py"
    spec = importlib.util.spec_from_file_location("generate_scenarios", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_generate_scenarios_creates_12_cases(tmp_path: Path) -> None:
    gen = _load_generator()
    manifest_path = gen.generate_scenarios(tmp_path, seed=42)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["scenario_count"] == 12
    cases = load_golden_scenarios(tmp_path)
    assert len(cases) == 12


def test_score_dialog_outcome_booking_and_escalation() -> None:
    expected = {
        "required_tools": ["book_appointment"],
        "expected_booked_count": 1,
        "expected_escalation_count": 0,
        "expected_reply_terms": ["2026-12-07"],
    }
    predicted = {
        "tools_called": ["check_availability", "book_appointment"],
        "booked_count": 1,
        "escalation_count": 0,
        "final_reply": "You are all set for 2026-12-07 at 10:00. Your confirmation code is HV-1234.",
    }
    res = score_dialog_outcome(expected, predicted)
    assert res.score == pytest.approx(1.0)
    assert res.passed is True

    # IEEE-754 float boundary: 0.35 + 0.35 + 0.0 + 0.10 == 0.80 must pass
    pred_boundary = {
        "tools_called": ["book_appointment"],
        "booked_count": 1,
        "escalation_count": 0,
        "final_reply": "Your appointment is confirmed for December seventh at nine.",
    }
    res_b = score_dialog_outcome(expected, pred_boundary)
    assert res_b.score == pytest.approx(0.8)
    assert res_b.passed is True


def test_run_receptionist_eval_mock_persists_run(tmp_path: Path) -> None:
    gen = _load_generator()
    ds_dir = tmp_path / "dataset"
    gen.generate_scenarios(ds_dir, seed=42)
    settings = Settings(
        openrouter_api_key="",
        default_model="openai/gpt-4o-mini",
        db_path=tmp_path / "receptionist.db",
        dataset_dir=ds_dir,
        prompts_dir=Path(__file__).resolve().parents[1] / "prompts",
        frontend_dist_dir=tmp_path / "dist",
        eval_max_cost_usd=0.25,
    )
    report = run_receptionist_eval(settings, model="openai/gpt-4o-mini", mode="mock")
    assert report.summary.case_count == 12
    assert report.summary.passed_count == 12
    assert report.summary.total_cost_usd == 0.0
    assert "mean_tool_accuracy" in report.summary.extra_metrics
    assert len(EvalStore(settings.db_path).list_runs()) == 1


def test_cli_live_mode_fails_fast_without_api_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(
        openrouter_api_key="",
        default_model="openai/gpt-4o-mini",
        db_path=tmp_path / "cli.db",
        dataset_dir=tmp_path / "dataset",
        prompts_dir=Path(__file__).resolve().parents[1] / "prompts",
        frontend_dist_dir=tmp_path / "dist",
        eval_max_cost_usd=0.25,
    )
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    rc = cli.main(["eval", "--mode", "live"])
    assert rc == 1
    assert EvalStore(settings.db_path).list_runs() == []
