"""Core domain-agnostic data contracts for the evaluation harness."""

from typing import Any, Literal

from pydantic import BaseModel, Field


class EvalCase(BaseModel):
    """Single golden test case fed into an evaluation suite."""

    case_id: str
    input_ref: str
    expected: dict[str, Any]
    tags: list[str] = Field(default_factory=list)


class PredictionOutput(BaseModel):
    """Raw predictor output plus execution telemetry for one case."""

    predicted: dict[str, Any]
    latency_ms: int
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0


class ScorerResult(BaseModel):
    """Output returned by a domain-specific case scorer."""

    passed: bool
    score: float
    field_scores: dict[str, float] = Field(default_factory=dict)


class EvalCaseResult(BaseModel):
    """Scored result for a single evaluated case."""

    case_id: str
    passed: bool
    score: float
    field_scores: dict[str, float] = Field(default_factory=dict)
    predicted: dict[str, Any] = Field(default_factory=dict)
    expected: dict[str, Any] = Field(default_factory=dict)
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    error: str | None = None
    tags: list[str] = Field(default_factory=list)


class EvalRunSummary(BaseModel):
    """Aggregated metrics for one evaluation suite run."""

    run_id: str
    suite_name: str
    model: str
    prompt_version: str
    mode: Literal["mock", "live"]
    case_count: int
    passed_count: int
    mean_score: float
    p50_latency_ms: int
    p95_latency_ms: int
    total_prompt_tokens: int
    total_completion_tokens: int
    total_cost_usd: float
    aborted_by_budget: bool
    created_at: str
    extra_metrics: dict[str, float] = Field(default_factory=dict)


class EvalRunReport(BaseModel):
    """Complete evaluation report containing summary and per-case results."""

    summary: EvalRunSummary
    results: list[EvalCaseResult]


class EvalComparison(BaseModel):
    """Side-by-side comparison between a baseline run and candidate run."""

    baseline: EvalRunSummary
    candidate: EvalRunSummary
    score_delta: float
    latency_p50_delta_ms: int
    cost_delta_usd: float
    case_diffs: list[dict[str, Any]]
    markdown_report: str
