"""Aggregation and latency percentile helpers for evaluation runs."""

import math
from typing import Literal

from eval_harness.types import EvalCaseResult, EvalRunSummary


def percentile_int(values: list[int], pct: float) -> int:
    """Compute nearest-rank integer percentile over a list of latencies."""
    if not values:
        return 0
    sorted_vals = sorted(values)
    rank = max(1, math.ceil((pct / 100.0) * len(sorted_vals)))
    idx = min(rank - 1, len(sorted_vals) - 1)
    return int(sorted_vals[idx])


def summarize_run(
    run_id: str,
    suite_name: str,
    model: str,
    prompt_version: str,
    mode: Literal["mock", "live"],
    results: list[EvalCaseResult],
    aborted_by_budget: bool,
    created_at: str,
    extra_metrics: dict[str, float] | None = None,
) -> EvalRunSummary:
    """Summarize case-level results into an EvalRunSummary."""
    case_count = len(results)
    passed_count = sum(1 for r in results if r.passed)
    mean_score = sum(r.score for r in results) / case_count if case_count else 0.0
    latencies = [r.latency_ms for r in results]
    return EvalRunSummary(
        run_id=run_id,
        suite_name=suite_name,
        model=model,
        prompt_version=prompt_version,
        mode=mode,
        case_count=case_count,
        passed_count=passed_count,
        mean_score=mean_score,
        p50_latency_ms=percentile_int(latencies, 50),
        p95_latency_ms=percentile_int(latencies, 95),
        total_prompt_tokens=sum(r.prompt_tokens for r in results),
        total_completion_tokens=sum(r.completion_tokens for r in results),
        total_cost_usd=sum(r.cost_usd for r in results),
        aborted_by_budget=aborted_by_budget,
        created_at=created_at,
        extra_metrics=extra_metrics or {},
    )
