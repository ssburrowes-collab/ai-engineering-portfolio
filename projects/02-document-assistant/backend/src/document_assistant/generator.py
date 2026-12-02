"""Grounded RAG answer generator, OpenRouter client, mock generator, and citation verifier."""

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import time
from typing import Any, Protocol
import uuid

from openai import BadRequestError, OpenAI
from pydantic import BaseModel, Field, ValidationError

from document_assistant.models import (
    AskResponse,
    Citation,
    ModelInfo,
    RetrievedChunk,
)
from document_assistant.retriever import RetrievalResult, should_pre_abstain

SUPPORTED_CHAT_MODELS: list[ModelInfo] = [
    ModelInfo(
        id="openai/gpt-4o-mini",
        label="GPT-4o Mini",
        prompt_per_1m_usd=0.15,
        completion_per_1m_usd=0.60,
    ),
    ModelInfo(
        id="google/gemini-2.5-flash",
        label="Gemini 2.5 Flash",
        prompt_per_1m_usd=0.30,
        completion_per_1m_usd=2.50,
    ),
    ModelInfo(
        id="google/gemini-2.5-flash-lite",
        label="Gemini 2.5 Flash Lite",
        prompt_per_1m_usd=0.10,
        completion_per_1m_usd=0.40,
    ),
]

_MODEL_MAP: dict[str, ModelInfo] = {m.id: m for m in SUPPORTED_CHAT_MODELS}
_BRACKET_CITE_RE = re.compile(r"\[(\d+)\]")


class GenerationError(Exception):
    """Raised when grounded answer generation fails."""


class GeneratedOutput(BaseModel):
    """Raw output returned by a RAG generator before citation verification."""

    answer: str
    cited_chunk_ids: list[str] = Field(default_factory=list)
    abstained: bool = False
    abstain_reason: str | None = None
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0


class GeneratorProtocol(Protocol):
    """Protocol implemented by OpenRouter and offline mock RAG generators."""

    def generate(
        self,
        question: str,
        retrieved: list[RetrievedChunk],
        *,
        model: str,
        prompt_version: str = "rag_v1",
    ) -> GeneratedOutput: ...


class _RagJsonEnvelope(BaseModel):
    answer: str
    cited_chunk_ids: list[str] = Field(default_factory=list)
    abstained: bool = False
    abstain_reason: str | None = None


_STRICT_RAG_FORMAT: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "rag_answer",
        "strict": True,
        "schema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["answer", "cited_chunk_ids", "abstained", "abstain_reason"],
            "properties": {
                "answer": {"type": "string"},
                "cited_chunk_ids": {"type": "array", "items": {"type": "string"}},
                "abstained": {"type": "boolean"},
                "abstain_reason": {"type": ["string", "null"]},
            },
        },
    },
}


def compute_chat_cost_usd(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    reported_cost: float | None = None,
) -> float:
    if reported_cost is not None:
        return float(reported_cost)
    info = _MODEL_MAP.get(model)
    if info is None:
        return 0.0
    return (
        (prompt_tokens / 1_000_000.0) * info.prompt_per_1m_usd
        + (completion_tokens / 1_000_000.0) * info.completion_per_1m_usd
    )


def _strip_json_fences(raw_text: str) -> str:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(
            r"^```(?:[a-zA-Z0-9_-]+)?\s*\r?\n?", "", text, count=1, flags=re.IGNORECASE
        )
        text = re.sub(r"\r?\n?```\s*$", "", text, count=1)
        text = text.strip()
    if not text.startswith("{"):
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    return text


def verify_citations(
    answer: str,
    cited_chunk_ids: list[str],
    retrieved: list[RetrievedChunk],
) -> tuple[list[Citation], list[str]]:
    """Verify inline [n] citations and cited_chunk_ids against retrieved chunks."""
    by_id: dict[str, tuple[int, RetrievedChunk]] = {
        rc.chunk.id: (idx, rc) for idx, rc in enumerate(retrieved, start=1)
    }
    hallucinated: list[str] = []
    verified_indices: list[int] = []

    for match in _BRACKET_CITE_RE.finditer(answer):
        idx = int(match.group(1))
        if 1 <= idx <= len(retrieved):
            if idx not in verified_indices:
                verified_indices.append(idx)
        else:
            token = f"[{idx}]"
            if token not in hallucinated:
                hallucinated.append(token)

    for cid in cited_chunk_ids:
        entry = by_id.get(cid)
        if entry is None:
            if cid not in hallucinated:
                hallucinated.append(cid)
        else:
            idx = entry[0]
            if idx not in verified_indices:
                verified_indices.append(idx)

    citations: list[Citation] = []
    for idx in sorted(verified_indices):
        rc = retrieved[idx - 1]
        excerpt = rc.chunk.text[:220].strip()
        if len(rc.chunk.text) > 220:
            excerpt += "..."
        citations.append(
            Citation(
                index=idx,
                chunk_id=rc.chunk.id,
                doc_id=rc.chunk.doc_id,
                filename=rc.chunk.filename,
                page_number=rc.chunk.page_number,
                section_heading=rc.chunk.section_heading,
                excerpt=excerpt,
            )
        )
    return citations, hallucinated


class OpenRouterGenerator:
    """Grounded RAG generator calling OpenRouter chat completions."""

    def __init__(
        self,
        api_key: str,
        prompts_dir: Path,
        client: Any | None = None,
    ) -> None:
        self.api_key = api_key
        self.prompts_dir = prompts_dir
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            if not self.api_key:
                raise GenerationError(
                    "OPENROUTER_API_KEY is not configured for live generation."
                )
            self._client = OpenAI(
                base_url="https://openrouter.ai/api/v1",
                api_key=self.api_key,
            )
        return self._client

    def _load_prompt(self, prompt_version: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", prompt_version):
            raise GenerationError(f"Invalid prompt_version '{prompt_version}'.")
        prompt_path = self.prompts_dir / f"{prompt_version}.txt"
        if not prompt_path.exists():
            raise GenerationError(f"Prompt version '{prompt_version}' not found.")
        return prompt_path.read_text(encoding="utf-8").strip()

    def _call_model(
        self, client: Any, model: str, messages: list[dict[str, Any]]
    ) -> Any:
        try:
            return client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=0.0,
                response_format=_STRICT_RAG_FORMAT,
            )
        except BadRequestError as exc:
            msg = str(exc).lower()
            if "response_format" in msg or "json_schema" in msg:
                return client.chat.completions.create(
                    model=model,
                    messages=messages,
                    temperature=0.0,
                    response_format={"type": "json_object"},
                )
            raise

    def generate(
        self,
        question: str,
        retrieved: list[RetrievedChunk],
        *,
        model: str,
        prompt_version: str = "rag_v1",
    ) -> GeneratedOutput:
        if model not in _MODEL_MAP:
            raise GenerationError(
                f"Unsupported model '{model}'. Allowed: {', '.join(_MODEL_MAP)}."
            )
        prompt_text = self._load_prompt(prompt_version)
        client = self._get_client()

        context_blocks: list[str] = []
        for idx, rc in enumerate(retrieved, start=1):
            heading = f" | section={rc.chunk.section_heading}" if rc.chunk.section_heading else ""
            context_blocks.append(
                f"[{idx}] chunk_id={rc.chunk.id} | file={rc.chunk.filename} | page={rc.chunk.page_number}{heading}\n"
                f"{rc.chunk.text}"
            )
        context_str = "\n\n".join(context_blocks)
        user_msg = (
            f"{prompt_text}\n\n"
            f"--- SOURCES ---\n{context_str}\n--- END SOURCES ---\n\n"
            f"Question: {question}\nReturn JSON only."
        )
        messages: list[dict[str, Any]] = [{"role": "user", "content": user_msg}]

        started = time.perf_counter()
        total_pt = 0
        total_ct = 0
        total_cost = 0.0
        last_err: Exception | None = None

        for attempt in range(2):
            try:
                resp = self._call_model(client, model, messages)
            except Exception as exc:
                raise GenerationError(
                    f"OpenRouter request failed: {type(exc).__name__}: {exc}"
                ) from exc

            usage = getattr(resp, "usage", None)
            if usage is not None:
                pt = int(getattr(usage, "prompt_tokens", 0) or 0)
                ct = int(getattr(usage, "completion_tokens", 0) or 0)
                reported = getattr(usage, "cost", None)
                if reported is None:
                    extra = getattr(usage, "model_extra", None) or {}
                    if isinstance(extra, dict):
                        reported = extra.get("cost")
                total_pt += pt
                total_ct += ct
                total_cost += compute_chat_cost_usd(
                    model, pt, ct, float(reported) if reported is not None else None
                )

            raw_text = ""
            if getattr(resp, "choices", None):
                raw_text = getattr(resp.choices[0].message, "content", "") or ""

            try:
                cleaned = _strip_json_fences(raw_text)
                env = _RagJsonEnvelope.model_validate(json.loads(cleaned))
                latency_ms = int((time.perf_counter() - started) * 1000)
                return GeneratedOutput(
                    answer=env.answer,
                    cited_chunk_ids=env.cited_chunk_ids,
                    abstained=env.abstained,
                    abstain_reason=env.abstain_reason,
                    latency_ms=latency_ms,
                    prompt_tokens=total_pt,
                    completion_tokens=total_ct,
                    cost_usd=total_cost,
                )
            except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                last_err = exc
                if attempt == 0:
                    messages.append({"role": "assistant", "content": raw_text})
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                f"Invalid JSON ({exc}). Return ONLY the corrected JSON object."
                            ),
                        }
                    )

        raise GenerationError(f"Model returned invalid JSON after retry: {last_err}")


class MockGenerator:
    """Deterministic zero-cost RAG generator for offline tests and demos."""

    def generate(
        self,
        question: str,
        retrieved: list[RetrievedChunk],
        *,
        model: str,
        prompt_version: str = "rag_v1",
    ) -> GeneratedOutput:
        if not retrieved:
            return GeneratedOutput(
                answer="Not found in the indexed documents.",
                cited_chunk_ids=[],
                abstained=True,
                abstain_reason="No retrieved chunks.",
                latency_ms=5,
                cost_usd=0.0,
            )
        top = retrieved[0]
        snippet = top.chunk.text.strip().replace("\n", " ")[:260]
        return GeneratedOutput(
            answer=f"{snippet} [1]",
            cited_chunk_ids=[top.chunk.id],
            abstained=False,
            abstain_reason=None,
            latency_ms=8,
            prompt_tokens=0,
            completion_tokens=0,
            cost_usd=0.0,
        )


def answer_question(
    *,
    question: str,
    retrieval: RetrievalResult,
    generator: GeneratorProtocol,
    model: str,
    conversation_id: str | None = None,
    prompt_version: str = "rag_v1",
) -> AskResponse:
    """Run pre-abstention gate, grounded generation, and citation verification."""
    conv_id = conversation_id or uuid.uuid4().hex[:12]
    msg_id = uuid.uuid4().hex[:12]
    now = datetime.now(timezone.utc).isoformat()

    abstain, reason = should_pre_abstain(retrieval)
    if abstain:
        return AskResponse(
            conversation_id=conv_id,
            message_id=msg_id,
            question=question,
            answer="Not found in the indexed documents.",
            abstained=True,
            abstain_reason=reason,
            citations=[],
            hallucinated_citations=[],
            retrieved_chunks=retrieval.chunks,
            retrieval_mode=retrieval.mode,
            model=model,
            latency_ms=0,
            prompt_tokens=retrieval.embedding_prompt_tokens,
            completion_tokens=0,
            cost_usd=retrieval.embedding_cost_usd,
            created_at=now,
        )

    gen_out = generator.generate(
        question, retrieval.chunks, model=model, prompt_version=prompt_version
    )
    citations, hallucinated = verify_citations(
        gen_out.answer, gen_out.cited_chunk_ids, retrieval.chunks
    )
    return AskResponse(
        conversation_id=conv_id,
        message_id=msg_id,
        question=question,
        answer=gen_out.answer,
        abstained=gen_out.abstained,
        abstain_reason=gen_out.abstain_reason,
        citations=[] if gen_out.abstained else citations,
        hallucinated_citations=hallucinated,
        retrieved_chunks=retrieval.chunks,
        retrieval_mode=retrieval.mode,
        model=model,
        latency_ms=gen_out.latency_ms,
        prompt_tokens=retrieval.embedding_prompt_tokens + gen_out.prompt_tokens,
        completion_tokens=gen_out.completion_tokens,
        cost_usd=retrieval.embedding_cost_usd + gen_out.cost_usd,
        created_at=now,
    )
