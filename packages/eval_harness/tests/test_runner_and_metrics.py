import pytest

from eval_harness.metrics import percentile_int
from eval_harness.runner import run_eval_suite
from eval_harness.types import EvalCase, PredictionOutput, ScorerResult


def test_percentile_empty_single_and_multi() -> None:
    assert percentile_int([], 50) == 0
    assert percentile_int([120], 95) == 120
    assert percentile_int([10, 20, 30, 40, 50], 50) == 30
    assert percentile_int([10, 20, 30, 40, 50], 95) == 50


def test_runner_isolates_predictor_exception() -> None:
    cases = [
        EvalCase(case_id="c1", input_ref="f1", expected={"x": 1}),
        EvalCase(case_id="c2", input_ref="f2", expected={"x": 2}),
    ]

    def predictor(case: EvalCase) -> PredictionOutput:
        if case.case_id == "c1":
            raise RuntimeError("boom")
        return PredictionOutput(
            predicted={"x": 2},
            latency_ms=50,
            prompt_tokens=10,
            completion_tokens=5,
            cost_usd=0.01,
        )

    def scorer(case: EvalCase, pred: PredictionOutput) -> ScorerResult:
        ok = pred.predicted == case.expected
        return ScorerResult(
            passed=ok,
            score=1.0 if ok else 0.0,
            field_scores={"x": 1.0 if ok else 0.0},
        )

    report = run_eval_suite(
        "s", cases, predictor, scorer, model="m", prompt_version="v1", mode="mock"
    )
    assert report.summary.case_count == 2
    assert report.summary.passed_count == 1
    assert report.results[0].error == "RuntimeError: boom"
    assert report.results[0].passed is False
    assert report.results[1].passed is True


def test_runner_aborts_when_budget_cap_reached() -> None:
    cases = [EvalCase(case_id=f"c{i}", input_ref=f"f{i}", expected={}) for i in range(4)]

    def predictor(case: EvalCase) -> PredictionOutput:
        return PredictionOutput(
            predicted={}, latency_ms=25, prompt_tokens=100, completion_tokens=20, cost_usd=0.06
        )

    def scorer(case: EvalCase, pred: PredictionOutput) -> ScorerResult:
        return ScorerResult(passed=True, score=1.0, field_scores={})

    report = run_eval_suite(
        "s",
        cases,
        predictor,
        scorer,
        model="m",
        prompt_version="v1",
        mode="live",
        max_cost_usd=0.10,
    )
    assert report.summary.aborted_by_budget is True
    assert report.summary.case_count == 2
    assert report.summary.total_cost_usd == pytest.approx(0.12)


def test_runner_aggregates_tokens_cost_and_extra_metrics() -> None:
    cases = [
        EvalCase(case_id="c1", input_ref="f1", expected={}),
        EvalCase(case_id="c2", input_ref="f2", expected={}),
    ]
    report = run_eval_suite(
        "s",
        cases,
        lambda c: PredictionOutput(
            predicted={"id": c.case_id},
            latency_ms=100,
            prompt_tokens=15,
            completion_tokens=5,
            cost_usd=0.002,
        ),
        lambda c, p: ScorerResult(passed=True, score=0.9, field_scores={"a": 0.9}),
        model="m",
        prompt_version="v1",
        mode="mock",
        extra_metrics_fn=lambda res: {"routing_accuracy": 1.0 if len(res) == 2 else 0.0},
    )
    assert report.summary.total_prompt_tokens == 30
    assert report.summary.total_completion_tokens == 10
    assert report.summary.mean_score == pytest.approx(0.9)
    assert report.summary.extra_metrics["routing_accuracy"] == pytest.approx(1.0)
