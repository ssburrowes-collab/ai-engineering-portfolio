import json
from pathlib import Path
from types import SimpleNamespace
import httpx
from openai import BadRequestError
import pytest

from document_assistant.generator import (
    GenerationError,
    MockGenerator,
    OpenRouterGenerator,
    answer_question,
    verify_citations,
)
from document_assistant.models import ChunkRecord, RetrievedChunk
from document_assistant.retriever import RetrievalResult


def _retrieved_sample() -> list[RetrievedChunk]:
    return [
        RetrievedChunk(
            chunk=ChunkRecord(
                id="doc1_0",
                doc_id="doc1",
                filename="pto.md",
                chunk_index=0,
                page_number=1,
                section_heading="PTO",
                char_start=0,
                char_end=50,
                text="Full-time employees accrue 20 days of PTO per year.",
            ),
            rank=1,
            bm25_rank=1,
            bm25_score=3.5,
            vector_rank=1,
            vector_score=0.82,
            rrf_score=0.032,
            final_score=0.032,
        )
    ]


def test_verify_citations_flags_hallucinated_bracket_and_unknown_chunk_id() -> None:
    retrieved = _retrieved_sample()
    citations, hallucinated = verify_citations(
        "Employees get 20 days [1] and unlimited snacks [99].",
        ["doc1_0", "fake_chunk_999"],
        retrieved,
    )
    assert len(citations) == 1
    assert citations[0].chunk_id == "doc1_0"
    assert citations[0].index == 1
    assert "[99]" in hallucinated
    assert "fake_chunk_999" in hallucinated


def test_pre_abstention_short_circuits_before_calling_generator() -> None:
    called = False

    class NeverCallGenerator:
        def generate(self, question, retrieved, *, model, prompt_version="rag_v1"):
            nonlocal called
            called = True
            raise AssertionError("Generator should not be called on pre-abstention")

    empty_retrieval = RetrievalResult(mode="hybrid", chunks=[], bm25_hit_count=0, max_vector_score=None)
    resp = answer_question(
        question="What is the lunar base policy?",
        retrieval=empty_retrieval,
        generator=NeverCallGenerator(),
        model="google/gemini-2.5-flash",
    )
    assert called is False
    assert resp.abstained is True
    assert resp.cost_usd == 0.0


def test_openrouter_generator_fallback_retry_and_path_traversal(tmp_path: Path) -> None:
    (tmp_path / "rag_v1.txt").write_text("Answer strictly from context.", encoding="utf-8")
    valid_json = json.dumps(
        {
            "answer": "Employees accrue 20 days of PTO [1].",
            "cited_chunk_ids": ["doc1_0"],
            "abstained": False,
            "abstain_reason": None,
        }
    )
    calls = 0

    class FallbackAndRetryCompletions:
        def create(self, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                req = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
                raise BadRequestError(
                    "json_schema unsupported",
                    response=httpx.Response(400, request=req),
                    body=None,
                )
            if calls == 2:
                return SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content="not json"))],
                    usage=SimpleNamespace(prompt_tokens=50, completion_tokens=10, cost=0.0001),
                )
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=f"```JSON\n{valid_json}\n```"))],
                usage=SimpleNamespace(prompt_tokens=60, completion_tokens=15, cost=0.0001),
            )

    gen = OpenRouterGenerator(
        api_key="k",
        prompts_dir=tmp_path,
        client=SimpleNamespace(chat=SimpleNamespace(completions=FallbackAndRetryCompletions())),
    )
    out = gen.generate("How many PTO days?", _retrieved_sample(), model="google/gemini-2.5-flash")
    assert out.abstained is False
    assert "20 days" in out.answer
    assert out.prompt_tokens == 110

    with pytest.raises(GenerationError, match="Invalid prompt_version"):
        gen.generate("Q", _retrieved_sample(), model="google/gemini-2.5-flash", prompt_version="../escape")


def test_mock_generator_offline_zero_cost() -> None:
    gen = MockGenerator()
    out = gen.generate("How many PTO days?", _retrieved_sample(), model="google/gemini-2.5-flash")
    assert out.cost_usd == 0.0
    assert out.abstained is False
    assert out.cited_chunk_ids == ["doc1_0"]
