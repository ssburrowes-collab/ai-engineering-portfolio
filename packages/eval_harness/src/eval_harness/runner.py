"""Budget-guarded evaluation suite runner."""

from datetime import datetime, timezone
import time
from typing import Callable, Literal
import uuid

from eval_harness.metrics import summarize_run
from eval_harness.types import (
    EvalCase,
    EvalCaseResult,
    EvalRunReport,
    PredictionOutput,
    ScorerResult,
)


def run_eval_suite(
    suite_name: str,
    cases: list[EvalCase],
    predictor: Callable[[EvalCase], PredictionOutput],
    scorer: Callable[[EvalCase, PredictionOutput], ScorerResult],
    *,
    model: str,
    prompt_version: str,
    mode: Literal["mock", "live"],
    max_cost_usd: float | None = None,
    extra_metrics_fn: Callable[[list[EvalCaseResult]], dict[str, float]] | None = None,
) -> EvalRunReport:
    """Execute an evaluation suite across cases with exception isolation and cost cap."""
    results: list[EvalCaseResult] = []
    cumulative_cost = 0.0
    aborted_by_budget = False

    for case in cases:
        if max_cost_usd is not None and cumulative_cost >= max_cost_usd:
            aborted_by_budget = True
            break

        started = time.perf_counter()
        try:
            prediction = predictor(case)
            scored = scorer(case, prediction)
            cumulative_cost += prediction.cost_usd
            results.append(
                EvalCaseResult(
                    case_id=case.case_id,
                    passed=scored.passed,
                    score=scored.score,
                    field_scores=scored.field_scores,
                    predicted=prediction.predicted,
                    expected=case.expected,
                    latency_ms=prediction.latency_ms,
                    prompt_tokens=prediction.prompt_tokens,
                    completion_tokens=prediction.completion_tokens,
                    cost_usd=prediction.cost_usd,
                    error=None,
                    tags=list(case.tags),
                )
            )
        except Exception as exc:
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            results.append(
                EvalCaseResult(
                    case_id=case.case_id,
                    passed=False,
                    score=0.0,
                    field_scores={},
                    predicted={},
                    expected=case.expected,
                    latency_ms=elapsed_ms,
                    prompt_tokens=0,
                    completion_tokens=0,
                    cost_usd=0.0,
                    error=f"{type(exc).__name__}: {exc}",
                    tags=list(case.tags),
                )
            )

    extra_metrics = extra_metrics_fn(results) if extra_metrics_fn is not None else {}
    run_id = uuid.uuid4().hex[:12]
    created_at = datetime.now(timezone.utc).isoformat()
    summary = summarize_run(
        run_id=run_id,
        suite_name=suite_name,
        model=model,
        prompt_version=prompt_version,
        mode=mode,
        results=results,
        aborted_by_budget=aborted_by_budget,
        created_at=created_at,
        extra_metrics=extra_metrics,
    )
    return EvalRunReport(summary=summary, results=results)
