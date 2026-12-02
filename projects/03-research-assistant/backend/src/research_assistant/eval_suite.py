"""Evaluation suite for the Research Assistant (research-golden-v1)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from eval_harness import (
    EvalCase,
    EvalCaseResult,
    EvalRunReport,
    EvalStore,
    PredictionOutput,
    ScorerResult,
    run_eval_suite,
)

from research_assistant.agent import run_research
from research_assistant.config import Settings
from research_assistant.models import ResearchDepth
from research_assistant.planner import MODEL_MAP, MockPlanner, OpenRouterPlanner
from research_assistant.searcher import CorpusSearcher
from research_assistant.synthesizer import MockSynthesizer, OpenRouterSynthesizer

SUITE_NAME = "research-golden-v1"


def load_golden_topics(dataset_dir: Path) -> list[EvalCase]:
    path = dataset_dir / "golden_topics.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [
        EvalCase(
            case_id=str(item["case_id"]),
            input_ref=str(item["topic"]),
            expected={
                "expect_insufficient_evidence": bool(item["expect_insufficient_evidence"]),
                "expected_source_ids": list(item.get("expected_source_ids", [])),
                "expected_facts": list(item.get("expected_facts", [])),
            },
            tags=["out_of_scope"] if item["expect_insufficient_evidence"] else ["answerable"],
        )
        for item in raw
    ]


def score_research_report(expected: dict[str, Any], predicted: dict[str, Any]) -> ScorerResult:
    expect_oos = bool(expected.get("expect_insufficient_evidence", False))
    report = dict(predicted.get("report", {}))
    sources = list(predicted.get("sources", []))

    insufficient = bool(report.get("insufficient_evidence", False))
    citations = list(report.get("citations", []))
    unverified = list(report.get("unverified_citations", []))
    sections = list(report.get("sections", []))
    findings = list(report.get("findings", []))
    summary = str(report.get("executive_summary", ""))

    if expect_oos:
        gap_ok = 1.0 if insufficient else 0.0
        cite_ok = 1.0 if not unverified else 0.0
        passed = insufficient and not unverified
        score = 1.0 if passed else 0.0
        return ScorerResult(
            score=score,
            passed=passed,
            field_scores={
                "source_recall": 1.0,
                "citation_validity": cite_ok,
                "fact_coverage": gap_ok,
                "structure_score": 1.0,
                "gap_detection": gap_ok,
            },
        )

    expected_ids = {str(s) for s in expected.get("expected_source_ids", [])}
    fetched_ids = {str(s.get("source_id", "")) for s in sources}
    if expected_ids:
        source_recall = len(expected_ids & fetched_ids) / len(expected_ids)
    else:
        source_recall = 1.0

    citation_validity = 1.0 if (not unverified and bool(citations) and not insufficient) else 0.0

    full_text = "\n".join(
        [
            summary,
            *(f"{sec.get('heading', '')}\n{sec.get('body', '')}" for sec in sections),
            *(str(f) for f in findings),
        ]
    ).lower()
    expected_facts = [str(f).lower() for f in expected.get("expected_facts", [])]
    if expected_facts:
        fact_coverage = sum(1 for f in expected_facts if f in full_text) / len(expected_facts)
    else:
        fact_coverage = 1.0 if full_text.strip() else 0.0

    structure_score = 1.0 if (summary.strip() and (sections or findings)) else 0.0
    gap_detection = 1.0 if not insufficient else 0.0

    score = (
        0.30 * source_recall
        + 0.25 * citation_validity
        + 0.35 * fact_coverage
        + 0.10 * structure_score
    )
    if insufficient:
        score = 0.0

    passed = score >= 0.75 and citation_validity == 1.0 and not insufficient
    return ScorerResult(
        score=round(score, 4),
        passed=passed,
        field_scores={
            "source_recall": round(source_recall, 4),
            "citation_validity": citation_validity,
            "fact_coverage": round(fact_coverage, 4),
            "structure_score": structure_score,
            "gap_detection": gap_detection,
        },
    )


def _compute_extra_metrics(results: list[EvalCaseResult]) -> dict[str, float]:
    if not results:
        return {}
    mapping = [
        ("mean_source_recall", "source_recall"),
        ("citation_validity_rate", "citation_validity"),
        ("mean_fact_coverage", "fact_coverage"),
        ("gap_detection_accuracy", "gap_detection"),
    ]
    out: dict[str, float] = {}
    for out_k, field_k in mapping:
        vals = [r.field_scores[field_k] for r in results if field_k in r.field_scores]
        if vals:
            out[out_k] = round(sum(vals) / len(vals), 4)
    return out


def run_research_eval(
    settings: Settings,
    *,
    model: str,
    mode: str = "mock",
    depth: ResearchDepth = "deep",
    max_cost_usd: float | None = None,
) -> EvalRunReport:
    if mode not in ("mock", "live"):
        raise ValueError(f"Unsupported mode: {mode}")
    if mode == "live" and not settings.openrouter_api_key:
        raise ValueError("OPENROUTER_API_KEY is required for live mode")

    cases = load_golden_topics(settings.dataset_dir)
    budget = settings.eval_max_cost_usd if max_cost_usd is None else max_cost_usd

    if mode == "live":
        if model not in MODEL_MAP:
            raise ValueError(f"Unsupported model '{model}'. Allowed: {', '.join(MODEL_MAP)}.")
        planner = OpenRouterPlanner(
            api_key=settings.openrouter_api_key,
            prompts_dir=settings.prompts_dir,
        )
        synthesizer = OpenRouterSynthesizer(
            api_key=settings.openrouter_api_key,
            prompts_dir=settings.prompts_dir,
        )
        planner._load_prompt("plan_v1")
        synthesizer._load_prompt("synth_v1")
    else:
        planner = MockPlanner()
        synthesizer = MockSynthesizer()

    searcher = CorpusSearcher(settings.dataset_dir)
    spent_usd = 0.0

    def predictor(case: EvalCase) -> PredictionOutput:
        nonlocal spent_usd
        case_budget = 0.10 if budget is None else min(0.10, max(0.0, budget - spent_usd))
        rec = run_research(
            topic=str(case.input_ref),
            searcher=searcher,
            planner=planner,
            synthesizer=synthesizer,
            search_mode="corpus",
            depth=depth,
            model=model,
            max_cost_usd=case_budget,
        )
        spent_usd += rec.total_cost_usd
        return PredictionOutput(
            predicted=rec.model_dump(mode="json"),
            latency_ms=rec.total_latency_ms,
            prompt_tokens=rec.total_prompt_tokens,
            completion_tokens=rec.total_completion_tokens,
            cost_usd=rec.total_cost_usd,
        )

    def scorer(case: EvalCase, prediction: PredictionOutput) -> ScorerResult:
        return score_research_report(case.expected, prediction.predicted)

    report = run_eval_suite(
        suite_name=SUITE_NAME,
        cases=cases,
        predictor=predictor,
        scorer=scorer,
        model=f"{model} [{depth}]",
        prompt_version="synth_v1",
        mode=mode,  # type: ignore[arg-type]
        max_cost_usd=budget,
        extra_metrics_fn=_compute_extra_metrics,
    )
    EvalStore(settings.db_path).save_run(report)
    return report
