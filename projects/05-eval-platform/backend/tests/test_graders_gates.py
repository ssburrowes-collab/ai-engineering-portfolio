from eval_harness import EvalCaseResult, EvalRunReport, EvalRunSummary
import pytest

from eval_platform.gates import evaluate_regression_gate
from eval_platform.graders import (
    MockJudge,
    grade_contains_terms,
    grade_json_schema,
)
from eval_platform.models import GatePolicy


def _make_report(
    run_id: str,
    scores: list[tuple[str, bool, float]],
    p50_ms: int = 500,
    cost_usd: float = 0.01,
) -> EvalRunReport:
    results = [
        EvalCaseResult(case_id=cid, passed=p, score=s, latency_ms=p50_ms)
        for cid, p, s in scores
    ]
    mean = sum(s for _, _, s in scores) / len(scores)
    passed_n = sum(1 for _, p, _ in scores if p)
    return EvalRunReport(
        summary=EvalRunSummary(
            run_id=run_id,
            suite_name="prompt-ab-golden-v1",
            model="openai/gpt-4o-mini",
            prompt_version="v1",
            mode="live",
            case_count=len(scores),
            passed_count=passed_n,
            mean_score=round(mean, 4),
            p50_latency_ms=p50_ms,
            p95_latency_ms=p50_ms + 100,
            total_prompt_tokens=100,
            total_completion_tokens=50,
            total_cost_usd=cost_usd,
            aborted_by_budget=False,
            created_at="2026-12-04T00:00:00Z",
        ),
        results=results,
    )


def test_deterministic_graders_and_mock_judge() -> None:
    assert grade_contains_terms("Use SQLite WAL mode with FTS5.", ["sqlite", "fts5"]) == 1.0
    assert grade_contains_terms("Use SQLite.", ["sqlite", "pgvector"]) == 0.5

    ok, parsed = grade_json_schema('{"priority": "high", "owner": "secops"}', ["priority", "owner"])
    assert ok == 1.0
    assert parsed["priority"] == "high"

    bad, _ = grade_json_schema("not json at all", ["priority"])
    assert bad == 0.0

    j = MockJudge().judge(
        question="Triage ticket",
        answer='{"priority": "high", "owner": "secops"}',
        rubric="Must include priority and owner",
        required_terms=["high", "secops"],
    )
    assert j.score == pytest.approx(1.0)


def test_regression_gate_passes_and_blocks_regressions() -> None:
    base = _make_report("base_1", [("c1", True, 0.9), ("c2", True, 0.9)], p50_ms=500, cost_usd=0.01)
    good_cand = _make_report("cand_ok", [("c1", True, 0.95), ("c2", True, 0.95)], p50_ms=600, cost_usd=0.02)
    bad_cand = _make_report("cand_bad", [("c1", True, 0.9), ("c2", False, 0.4)], p50_ms=2500, cost_usd=0.50)

    policy = GatePolicy(min_pass_rate=0.80, max_score_drop=0.05, max_p50_latency_increase_ms=1000, max_cost_usd=0.25)

    v_ok = evaluate_regression_gate(base, good_cand, policy)
    assert v_ok.passed is True
    assert v_ok.regressed_cases == []

    v_bad = evaluate_regression_gate(base, bad_cand, policy)
    assert v_bad.passed is False
    assert "c2" in v_bad.regressed_cases
    assert any(not c.passed for c in v_bad.checks)
