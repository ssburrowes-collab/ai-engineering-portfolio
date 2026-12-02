"""Pydantic data models for the Research Assistant."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

SearchMode = Literal["web", "corpus"]
ResearchDepth = Literal["shallow", "deep"]


class ModelInfo(BaseModel):
    id: str
    label: str
    prompt_per_1m_usd: float
    completion_per_1m_usd: float


class SearchHit(BaseModel):
    title: str
    url: str
    snippet: str
    subquestion: str


class FetchedSource(BaseModel):
    source_id: str
    index: int
    title: str
    url: str
    snippet: str
    content: str
    subquestion: str
    status: Literal["ok", "fallback", "error"] = "ok"


class TraceStep(BaseModel):
    stage: Literal["plan", "search", "fetch", "synthesize", "verify"]
    status: Literal["ok", "skipped", "budget_cap", "error"]
    detail: str
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0


class ReportSection(BaseModel):
    heading: str
    body: str


class VerifiedCitation(BaseModel):
    index: int
    source_id: str
    title: str
    url: str
    excerpt: str


class ResearchReport(BaseModel):
    executive_summary: str
    sections: list[ReportSection] = Field(default_factory=list)
    findings: list[str] = Field(default_factory=list)
    evidence_gaps: list[str] = Field(default_factory=list)
    insufficient_evidence: bool = False
    citations: list[VerifiedCitation] = Field(default_factory=list)
    unverified_citations: list[str] = Field(default_factory=list)


class ResearchRunRecord(BaseModel):
    run_id: str
    topic: str
    search_mode: SearchMode
    depth: ResearchDepth
    model: str
    subquestions: list[str] = Field(default_factory=list)
    sources: list[FetchedSource] = Field(default_factory=list)
    report: ResearchReport
    trace: list[TraceStep] = Field(default_factory=list)
    budget_exceeded: bool = False
    total_latency_ms: int = 0
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    total_cost_usd: float = 0.0
    created_at: str


class ResearchRequest(BaseModel):
    topic: str = Field(min_length=3, max_length=500)
    search_mode: SearchMode = "corpus"
    depth: ResearchDepth = "deep"
    model: str | None = None
    max_subquestions: int | None = Field(default=None, ge=1, le=5)
    max_sources: int | None = Field(default=None, ge=1, le=10)
    max_cost_usd: float = Field(default=0.10, ge=0.0, le=1.0)

    @field_validator("topic")
    @classmethod
    def strip_topic(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("topic must contain at least 3 non-whitespace characters")
        return cleaned


class EvalRunRequest(BaseModel):
    mode: Literal["mock", "live"] = "mock"
    depth: ResearchDepth = "deep"
    model: str | None = None
    max_cost_usd: float | None = Field(default=None, ge=0.0)
