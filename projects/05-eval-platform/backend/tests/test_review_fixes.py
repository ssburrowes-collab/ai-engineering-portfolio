"""Regression tests for Build 5 code-review findings."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from eval_harness import EvalCaseResult, EvalRunReport, EvalRunSummary, EvalStore

from eval_platform.cli import main as cli_main
from eval_platform.config import load_settings
from eval_platform.experiments import run_prompt_ab_eval
from eval_platform.gates import evaluate_regression_gate
from eval_platform.graders import OpenRouterJudge, grade_json_schema
from eval_platform.models import GatePolicy
from eval_platform.registry import EvalRegistry


def _make_report(
    *,
    run_id: str,
    suite_name: str = "prompt-ab-golden-v1",
    case_ids: list[str] | None = None,
    aborted: bool = False,
    mean_score: float = 0.95,
    cost: float = 0.01,
) -> EvalRunReport:
    ids = case_ids if case_ids is not None else ["c1", "c2"]
    results = [
        EvalCaseResult(
            case_id=cid,
            passed=True,
            score=mean_score,
            latency_ms=100,
            cost_usd=cost / max(1, len(ids)),
        )
        for cid in ids
    ]
    summary = EvalRunSummary(
        run_id=run_id,
        suite_name=suite_name,
        model="openai/gpt-4o-mini",
        prompt_version="v2_structured",
        mode="mock",
        case_count=len(results),
        passed_count=len(results),
        mean_score=mean_score,
        p50_latency_ms=100,
        p95_latency_ms=120,
        total_prompt_tokens=100,
        total_completion_tokens=50,
        total_cost_usd=cost,
        aborted_by_budget=aborted,
        created_at="2026-12-04T12:00:00Z",
    )
    return EvalRunReport(summary=summary, results=results)


def test_grade_json_schema_rejects_null_and_empty_collections() -> None:
    raw = json.dumps({"priority": None, "owner_team": [], "action_required": "fix", "sla_hours": {}})
    score, _ = grade_json_schema(raw, ["priority", "owner_team", "action_required", "sla_hours"])
    assert score == 0.25


def test_openrouter_judge_handles_empty_choices_non_json_and_nan() -> None:
    class FakeClient:
        def __init__(self, responses: list[object]) -> None:
            self._responses = list(responses)
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

        def _create(self, **kwargs: object) -> object:
            _ = kwargs
            return self._responses.pop(0)

    empty_resp = SimpleNamespace(choices=[], usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5))
    bad_json_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="not json"))],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5),
    )
    nan_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"score": "NaN", "rationale": "x"}'))],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5),
    )

    judge = OpenRouterJudge(
        api_key="test",
        model="openai/gpt-4o-mini",
        client=FakeClient([empty_resp, bad_json_resp, nan_resp]),
    )
    r1 = judge.judge(question="q", answer="a", rubric="r")
    r2 = judge.judge(question="q", answer="a", rubric="r")
    r3 = judge.judge(question="q", answer="a", rubric="r")
    assert r1.score == 0.0 and r1.prompt_tokens == 10 and r1.cost_usd > 0
    assert r2.score == 0.0 and "non-JSON" in r2.rationale
    assert r3.score == 0.0 and "non-finite" in r3.rationale


def test_gate_fails_on_aborted_partial_run_and_suite_mismatch() -> None:
    base = _make_report(run_id="base", case_ids=["c1", "c2", "c3"])
    partial_cand = _make_report(run_id="cand", case_ids=["c1"], aborted=True)
    verdict = evaluate_regression_gate(base, partial_cand, GatePolicy())
    assert verdict.passed is False
    assert "c2" in verdict.regressed_cases and "c3" in verdict.regressed_cases

    other_suite = _make_report(run_id="cand2", suite_name="rag-golden-v1", case_ids=["c1", "c2", "c3"])
    verdict2 = evaluate_regression_gate(base, other_suite, GatePolicy())
    assert verdict2.passed is False
    suite_check = next(c for c in verdict2.checks if c.name == "suite_match")
    assert suite_check.passed is False


def test_live_judge_cost_is_counted_and_enforces_budget_cap(tmp_path: Path) -> None:
    class FakeLiveClient:
        def __init__(self) -> None:
            self.calls = 0
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

        def _create(self, **kwargs: object) -> object:
            _ = kwargs
            self.calls += 1
            if self.calls % 2 == 1:
                content = json.dumps(
                    {
                        "priority": "urgent",
                        "owner_team": "security",
                        "action_required": "Revoke leaked API key immediately",
                        "sla_hours": 1,
                    }
                )
            else:
                content = json.dumps({"score": 0.9, "rationale": "good"})
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
                usage=SimpleNamespace(prompt_tokens=100_000, completion_tokens=50_000),
            )

    cfg = load_settings()
    cfg = cfg.model_copy(update={"db_path": tmp_path / "eval.db", "openrouter_api_key": "fake"})
    fake = FakeLiveClient()
    report = run_prompt_ab_eval(
        cfg,
        model="openai/gpt-4o-mini",
        prompt_version="v2_structured",
        mode="live",
        use_llm_judge=True,
        max_cost_usd=0.05,
        client=fake,
    )
    assert report.summary.aborted_by_budget is True
    assert report.summary.case_count < 10
    assert report.summary.total_cost_usd > 0.05
    assert report.summary.total_prompt_tokens >= 200_000


def test_registry_reads_readonly_and_handles_missing_tables(tmp_path: Path) -> None:
    empty_db = tmp_path / "empty.db"
    sqlite3.connect(empty_db).close()

    cfg = load_settings().model_copy(update={"db_path": empty_db})
    reg = EvalRegistry(cfg)
    assert reg.list_runs(project_id="05-eval-platform") == []
    assert reg.get_run("05-eval-platform", "missing") is None

    populated_db = tmp_path / "pop.db"
    EvalStore(populated_db).save_run(_make_report(run_id="r1"))
    cfg2 = cfg.model_copy(update={"db_path": populated_db})
    reg2 = EvalRegistry(cfg2)
    assert len(reg2.list_runs(project_id="05-eval-platform")) == 1
    assert reg2.get_run("05-eval-platform", "r1") is not None


def test_cli_rejects_partial_baseline_without_candidate(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("EVAL_PLATFORM_DB_PATH", str(tmp_path / "eval.db"))
    code = cli_main(["gate", "--project", "05-eval-platform", "--baseline", "only-one"])
    assert code == 1
