from __future__ import annotations

import json
import math
import tempfile
from pathlib import Path
from typing import Any, Literal

from eval_harness import (
    EvalCase,
    EvalCaseResult,
    EvalRunReport,
    EvalStore,
    PredictionOutput,
    ScorerResult,
    run_eval_suite,
)

from document_assistant.chunker import chunk_pages, extract_document_pages
from document_assistant.config import Settings
from document_assistant.embedder import MockEmbedder, OpenRouterEmbedder
from document_assistant.generator import MockGenerator, OpenRouterGenerator, answer_question
from document_assistant.retriever import retrieve_chunks
from document_assistant.store import RagStore

SUITE_NAME = "rag-golden-v1"
RetrievalMode = Literal["hybrid", "bm25", "vector"]
ChunkStrategy = Literal["paragraph", "fixed"]


def load_golden_qa_cases(dataset_dir: Path) -> list[EvalCase]:
    qa_path = dataset_dir / "golden_qa.json"
    raw = json.loads(qa_path.read_text(encoding="utf-8"))
    cases: list[EvalCase] = []
    for item in raw:
        cases.append(
            EvalCase(
                case_id=str(item["case_id"]),
                input_ref=str(item["question"]),
                expected={
                    "should_abstain": bool(item["should_abstain"]),
                    "expected_doc_filenames": list(item.get("expected_doc_filenames", [])),
                    "expected_evidence_terms": list(item.get("expected_evidence_terms", [])),
                },
                tags=["unanswerable"] if item["should_abstain"] else ["answerable"],
            )
        )
    return cases


def score_rag_prediction(expected: dict[str, Any], predicted: dict[str, Any]) -> ScorerResult:
    should_abstain = bool(expected.get("should_abstain", False))
    abstained = bool(predicted.get("abstained", False))
    hallucinated = list(predicted.get("hallucinated_citations", []))
    citations = list(predicted.get("citations", []))
    answer = str(predicted.get("answer", ""))
    retrieved_chunks = list(predicted.get("retrieved_chunks", []))

    if should_abstain:
        abstention_correct = 1.0 if abstained else 0.0
        citation_valid = 1.0 if not hallucinated else 0.0
        passed = abstained and not hallucinated
        score = 1.0 if passed else 0.0
        return ScorerResult(
            score=score,
            passed=passed,
            field_scores={
                "recall_at_k": 1.0,
                "mrr": 1.0,
                "citation_valid": citation_valid,
                "answer_coverage": 1.0 if abstained else 0.0,
                "abstention_correct": abstention_correct,
            },
        )

    expected_docs = {str(f).lower() for f in expected.get("expected_doc_filenames", [])}
    expected_terms = [str(t).lower() for t in expected.get("expected_evidence_terms", [])]
    min_term_hits = math.ceil(len(expected_terms) / 2) if expected_terms else 0

    def _chunk_matches(rc: dict[str, Any]) -> bool:
        chunk_data = rc.get("chunk", {})
        fname = str(chunk_data.get("filename", "")).lower()
        if expected_docs and fname not in expected_docs:
            return False
        if expected_terms:
            text_lower = str(chunk_data.get("text", "")).lower()
            hits = sum(1 for term in expected_terms if term in text_lower)
            if hits < min_term_hits:
                return False
        return True

    recall_at_k = 1.0 if (not expected_docs and not expected_terms) or any(_chunk_matches(rc) for rc in retrieved_chunks) else 0.0

    mrr = 0.0
    if not expected_docs and not expected_terms:
        mrr = 1.0
    else:
        for idx, rc in enumerate(retrieved_chunks, start=1):
            if _chunk_matches(rc):
                mrr = 1.0 / idx
                break

    citation_valid = 1.0 if (not hallucinated and bool(citations) and not abstained) else 0.0
    abstention_correct = 1.0 if not abstained else 0.0

    answer_lower = answer.lower()
    if expected_terms:
        hits = sum(1 for term in expected_terms if term in answer_lower)
        answer_coverage = hits / len(expected_terms)
    else:
        answer_coverage = 1.0 if answer_lower.strip() else 0.0

    score = (
        0.35 * recall_at_k
        + 0.20 * mrr
        + 0.20 * citation_valid
        + 0.25 * answer_coverage
    )
    if abstained:
        score = 0.0

    passed = score >= 0.75 and abstention_correct == 1.0 and citation_valid == 1.0
    return ScorerResult(
        score=round(score, 4),
        passed=passed,
        field_scores={
            "recall_at_k": round(recall_at_k, 4),
            "mrr": round(mrr, 4),
            "citation_valid": citation_valid,
            "answer_coverage": round(answer_coverage, 4),
            "abstention_correct": abstention_correct,
        },
    )


def _compute_extra_metrics(results: list[EvalCaseResult]) -> dict[str, float]:
    if not results:
        return {}
    keys = [
        ("mean_recall_at_k", "recall_at_k"),
        ("mean_mrr", "mrr"),
        ("citation_validity_rate", "citation_valid"),
        ("abstention_accuracy", "abstention_correct"),
        ("mean_answer_coverage", "answer_coverage"),
    ]
    out: dict[str, float] = {}
    for out_key, field_key in keys:
        vals = [r.field_scores[field_key] for r in results if field_key in r.field_scores]
        if vals:
            out[out_key] = round(sum(vals) / len(vals), 4)
    return out


def _index_corpus_into_store(
    store: RagStore,
    dataset_dir: Path,
    embedder: OpenRouterEmbedder | MockEmbedder,
    chunk_strategy: ChunkStrategy,
) -> float:
    manifest = json.loads((dataset_dir / "manifest.json").read_text(encoding="utf-8"))
    embed_cost = 0.0
    for doc_meta in manifest["documents"]:
        file_path = dataset_dir / doc_meta["file_path"]
        mime_type, pages = extract_document_pages(doc_meta["filename"], file_path.read_bytes())
        chunks = chunk_pages(
            pages,
            strategy=chunk_strategy,
            chunk_size=800,
            chunk_overlap=150,
        )
        emb_result = embedder.embed_texts([c.text for c in chunks])
        embed_cost += emb_result.cost_usd
        store.add_document_with_chunks(
            filename=doc_meta["filename"],
            mime_type=mime_type,
            page_count=len(pages),
            chunk_strategy=chunk_strategy,
            chunk_size=800,
            chunk_overlap=150,
            embedding_model=embedder.model_name,
            chunks=chunks,
            vectors=emb_result.vectors,
        )
    return embed_cost


def run_rag_eval(
    settings: Settings,
    model: str,
    mode: str = "mock",
    retrieval_mode: RetrievalMode = "hybrid",
    chunk_strategy: ChunkStrategy = "paragraph",
    top_k: int = 5,
    prompt_version: str = "rag_v1",
    max_cost_usd: float | None = None,
) -> EvalRunReport:
    if mode not in ("mock", "live"):
        raise ValueError(f"Unsupported mode: {mode}")
    if mode == "live" and not settings.openrouter_api_key:
        raise ValueError("OPENROUTER_API_KEY is required for live mode")

    cases = load_golden_qa_cases(settings.dataset_dir)
    budget = settings.eval_max_cost_usd if max_cost_usd is None else max_cost_usd

    embedder: OpenRouterEmbedder | MockEmbedder
    generator: OpenRouterGenerator | MockGenerator
    if mode == "live":
        from document_assistant.generator import SUPPORTED_CHAT_MODELS

        allowed_ids = {m.id for m in SUPPORTED_CHAT_MODELS}
        if model not in allowed_ids:
            raise ValueError(f"Unsupported model '{model}'. Allowed: {', '.join(sorted(allowed_ids))}.")
        embedder = OpenRouterEmbedder(
            api_key=settings.openrouter_api_key,
            model_name=settings.embedding_model,
        )
        generator = OpenRouterGenerator(
            api_key=settings.openrouter_api_key,
            prompts_dir=settings.prompts_dir,
        )
        generator._load_prompt(prompt_version)
        if budget is not None and budget <= 0.0:
            report = run_eval_suite(
                suite_name=SUITE_NAME,
                cases=cases,
                predictor=lambda c: PredictionOutput(predicted={}),
                scorer=lambda c, p: ScorerResult(score=0.0, passed=False),
                model=f"{model} [{retrieval_mode}/{chunk_strategy}]",
                prompt_version=prompt_version,
                mode="live",
                max_cost_usd=budget,
                extra_metrics_fn=_compute_extra_metrics,
            )
            EvalStore(settings.db_path).save_run(report)
            return report
    else:
        embedder = MockEmbedder()
        generator = MockGenerator()

    with tempfile.TemporaryDirectory(prefix="rag_eval_", ignore_cleanup_errors=True) as tmp_dir:
        ephemeral_db = Path(tmp_dir) / "eval_corpus.db"
        rag_store = RagStore(ephemeral_db)
        corpus_embed_cost = _index_corpus_into_store(
            rag_store,
            settings.dataset_dir,
            embedder=embedder,
            chunk_strategy=chunk_strategy,
        )
        first_case = True

        def predictor(case: EvalCase) -> PredictionOutput:
            nonlocal first_case
            question = str(case.input_ref)
            retrieval = retrieve_chunks(
                rag_store,
                embedder,
                question,
                mode=retrieval_mode,
                top_k=top_k,
            )
            rag_res = answer_question(
                question=question,
                retrieval=retrieval,
                generator=generator,
                model=model,
                prompt_version=prompt_version,
            )
            extra_cost = 0.0
            if first_case:
                extra_cost += corpus_embed_cost
                first_case = False
            return PredictionOutput(
                predicted=rag_res.model_dump(mode="json"),
                latency_ms=rag_res.latency_ms,
                prompt_tokens=rag_res.prompt_tokens,
                completion_tokens=rag_res.completion_tokens,
                cost_usd=rag_res.cost_usd + extra_cost,
            )

        def scorer(case: EvalCase, prediction: PredictionOutput) -> ScorerResult:
            return score_rag_prediction(case.expected, prediction.predicted)

        report = run_eval_suite(
            suite_name=SUITE_NAME,
            cases=cases,
            predictor=predictor,
            scorer=scorer,
            model=f"{model} [{retrieval_mode}/{chunk_strategy}]",
            prompt_version=prompt_version,
            mode=mode,  # type: ignore[arg-type]
            max_cost_usd=budget,
            extra_metrics_fn=_compute_extra_metrics,
        )
        EvalStore(settings.db_path).save_run(report)
        return report
