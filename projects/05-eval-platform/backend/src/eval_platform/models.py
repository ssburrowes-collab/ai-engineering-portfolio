"""Pydantic schemas for the Evaluation Platform."""

from __future__ import annotations

from typing import Literal

from eval_harness import EvalRunSummary
from pydantic import BaseModel, Field


class ModelInfo(BaseModel):
    id: str
    label: str
    prompt_per_1m_usd: float
    completion_per_1m_usd: float


class ProjectEvalOverview(BaseModel):
    project_id: str
    label: str
    suite_name: str
    db_exists: bool
    run_count: int
    latest_run: EvalRunSummary | None = None


class GatePolicy(BaseModel):
    min_pass_rate: float = Field(default=0.80, ge=0.0, le=1.0)
    max_score_drop: float = Field(default=0.05, ge=0.0, le=1.0)
    max_p50_latency_increase_ms: int = Field(default=1000, ge=0)
    max_cost_usd: float = Field(default=0.25, ge=0.0)


class GateCheckResult(BaseModel):
    name: str
    passed: bool
    actual: str
    threshold: str


class GateVerdict(BaseModel):
    passed: bool
    baseline_run_id: str
    candidate_run_id: str
    checks: list[GateCheckResult] = Field(default_factory=list)
    regressed_cases: list[str] = Field(default_factory=list)
    improved_cases: list[str] = Field(default_factory=list)
    markdown_report: str


class ExperimentRunRequest(BaseModel):
    mode: Literal["mock", "live"] = "mock"
    prompt_version: Literal["v1_naive", "v2_structured"] = "v2_structured"
    model: str | None = None
    use_llm_judge: bool = False
    max_cost_usd: float | None = Field(default=None, ge=0.0)


class GateEvaluateRequest(BaseModel):
    project_id: str
    baseline_run_id: str
    candidate_run_id: str
    policy: GatePolicy = Field(default_factory=GatePolicy)
