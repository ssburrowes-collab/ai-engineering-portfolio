"""Deterministic state-machine research agent: plan -> search -> fetch -> synthesize -> verify."""

from __future__ import annotations

import math
import time
import uuid
from datetime import datetime, timezone

from research_assistant.models import (
    FetchedSource,
    ResearchDepth,
    ResearchReport,
    ResearchRunRecord,
    SearchHit,
    SearchMode,
    TraceStep,
)
from research_assistant.planner import PlannerProtocol
from research_assistant.searcher import SearcherProtocol
from research_assistant.synthesizer import SynthesizerProtocol, verify_report_citations


def depth_defaults(depth: ResearchDepth) -> tuple[int, int]:
    if depth == "shallow":
        return 1, 2
    return 3, 6


def run_research(
    *,
    topic: str,
    searcher: SearcherProtocol,
    planner: PlannerProtocol,
    synthesizer: SynthesizerProtocol,
    search_mode: SearchMode = "corpus",
    depth: ResearchDepth = "deep",
    model: str = "openai/gpt-4o-mini",
    max_subquestions: int | None = None,
    max_sources: int | None = None,
    max_cost_usd: float = 0.10,
    plan_prompt_version: str = "plan_v1",
    synth_prompt_version: str = "synth_v1",
) -> ResearchRunRecord:
    default_subq, default_src = depth_defaults(depth)
    eff_subq = max_subquestions if max_subquestions is not None else default_subq
    eff_src = max_sources if max_sources is not None else default_src

    run_id = uuid.uuid4().hex[:12]
    started_all = time.perf_counter()
    trace: list[TraceStep] = []
    total_prompt = 0
    total_completion = 0
    total_cost = 0.0
    budget_exceeded = False

    # Stage 1: Plan
    if eff_subq == 1:
        subquestions = [topic.strip()]
        trace.append(
            TraceStep(
                stage="plan",
                status="ok",
                detail="Single-query shallow plan (1 sub-question).",
                latency_ms=0,
            )
        )
    elif max_cost_usd <= 0.0:
        budget_exceeded = True
        subquestions = [topic.strip()]
        trace.append(
            TraceStep(
                stage="plan",
                status="budget_cap",
                detail=f"Skipped LLM planner because max_cost_usd=${max_cost_usd:.4f}.",
            )
        )
    else:
        plan_out = planner.plan(
            topic,
            max_subquestions=eff_subq,
            model=model,
            prompt_version=plan_prompt_version,
        )
        subquestions = plan_out.subquestions[:eff_subq]
        total_prompt += plan_out.prompt_tokens
        total_completion += plan_out.completion_tokens
        total_cost += plan_out.cost_usd
        trace.append(
            TraceStep(
                stage="plan",
                status="ok",
                detail=f"Planned {len(subquestions)} sub-questions.",
                latency_ms=plan_out.latency_ms,
                prompt_tokens=plan_out.prompt_tokens,
                completion_tokens=plan_out.completion_tokens,
                cost_usd=plan_out.cost_usd,
            )
        )

    # Stage 2: Search & deduplicate URLs across all sub-questions (round-robin)
    t_search = time.perf_counter()
    seen_urls: set[str] = set()
    dedup_hits: list[SearchHit] = []
    per_q = max(2, math.ceil(eff_src / max(1, len(subquestions))))
    per_subq_hits = [searcher.search(sq, max_results=per_q) for sq in subquestions]
    max_len = max((len(h) for h in per_subq_hits), default=0)
    for rank_i in range(max_len):
        for bucket in per_subq_hits:
            if rank_i >= len(bucket):
                continue
            hit = bucket[rank_i]
            if hit.url in seen_urls:
                continue
            seen_urls.add(hit.url)
            dedup_hits.append(hit)
            if len(dedup_hits) >= eff_src:
                break
        if len(dedup_hits) >= eff_src:
            break
    trace.append(
        TraceStep(
            stage="search",
            status="ok",
            detail=f"Found {len(dedup_hits)} unique candidate sources across {len(subquestions)} queries.",
            latency_ms=int((time.perf_counter() - t_search) * 1000),
        )
    )

    # Stage 3: Fetch
    t_fetch = time.perf_counter()
    sources: list[FetchedSource] = []
    for idx, hit in enumerate(dedup_hits[:eff_src], start=1):
        sources.append(searcher.fetch(hit, index=idx))
    trace.append(
        TraceStep(
            stage="fetch",
            status="ok",
            detail=f"Fetched {len(sources)} sources.",
            latency_ms=int((time.perf_counter() - t_fetch) * 1000),
        )
    )

    # Stage 4 & 5: Synthesize & Verify
    if not sources:
        trace.append(
            TraceStep(
                stage="synthesize",
                status="skipped",
                detail="Skipped synthesis because 0 sources matched the topic.",
            )
        )
        trace.append(
            TraceStep(
                stage="verify",
                status="skipped",
                detail="No citations to verify.",
            )
        )
        report = ResearchReport(
            executive_summary=f"Insufficient evidence: no sources matched '{topic}'.",
            sections=[],
            findings=[],
            evidence_gaps=[f"No relevant sources found for '{topic}'."],
            insufficient_evidence=True,
            citations=[],
            unverified_citations=[],
        )
    elif total_cost >= max_cost_usd:
        budget_exceeded = True
        trace.append(
            TraceStep(
                stage="synthesize",
                status="budget_cap",
                detail=f"Stopped before synthesis: cost ${total_cost:.4f} reached cap ${max_cost_usd:.4f}.",
            )
        )
        trace.append(
            TraceStep(
                stage="verify",
                status="skipped",
                detail="Skipped verification after budget cap.",
            )
        )
        report = ResearchReport(
            executive_summary="Budget cap reached before synthesis.",
            evidence_gaps=["Synthesis skipped due to per-job cost cap."],
            insufficient_evidence=True,
        )
    else:
        synth_out = synthesizer.synthesize(
            topic,
            sources,
            model=model,
            prompt_version=synth_prompt_version,
        )
        total_prompt += synth_out.prompt_tokens
        total_completion += synth_out.completion_tokens
        total_cost += synth_out.cost_usd
        trace.append(
            TraceStep(
                stage="synthesize",
                status="ok",
                detail=f"Synthesized {len(synth_out.sections)} sections and {len(synth_out.findings)} findings.",
                latency_ms=synth_out.latency_ms,
                prompt_tokens=synth_out.prompt_tokens,
                completion_tokens=synth_out.completion_tokens,
                cost_usd=synth_out.cost_usd,
            )
        )

        t_ver = time.perf_counter()
        citations, unverified = verify_report_citations(
            executive_summary=synth_out.executive_summary,
            sections=synth_out.sections,
            findings=synth_out.findings,
            cited_source_ids=synth_out.cited_source_ids,
            sources=sources,
        )
        trace.append(
            TraceStep(
                stage="verify",
                status="ok",
                detail=f"Verified {len(citations)} citations ({len(unverified)} unverified).",
                latency_ms=int((time.perf_counter() - t_ver) * 1000),
            )
        )
        report = ResearchReport(
            executive_summary=synth_out.executive_summary,
            sections=synth_out.sections,
            findings=synth_out.findings,
            evidence_gaps=synth_out.evidence_gaps,
            insufficient_evidence=synth_out.insufficient_evidence,
            citations=[] if synth_out.insufficient_evidence else citations,
            unverified_citations=unverified,
        )

    return ResearchRunRecord(
        run_id=run_id,
        topic=topic.strip(),
        search_mode=search_mode,
        depth=depth,
        model=model,
        subquestions=subquestions,
        sources=sources,
        report=report,
        trace=trace,
        budget_exceeded=budget_exceeded,
        total_latency_ms=int((time.perf_counter() - started_all) * 1000),
        total_prompt_tokens=total_prompt,
        total_completion_tokens=total_completion,
        total_cost_usd=total_cost,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
