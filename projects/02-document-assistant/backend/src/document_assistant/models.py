"""Pydantic v2 domain and API schemas for the Hybrid RAG document assistant."""

from typing import Literal

from pydantic import BaseModel, Field


class DocumentRecord(BaseModel):
    """Indexed document metadata stored in SQLite."""

    id: str
    filename: str
    mime_type: str
    page_count: int
    chunk_strategy: Literal["paragraph", "fixed"]
    chunk_size: int
    chunk_overlap: int
    chunk_count: int
    embedding_model: str
    created_at: str


class ChunkRecord(BaseModel):
    """Single indexed text chunk belonging to a document."""

    id: str
    doc_id: str
    filename: str
    chunk_index: int
    page_number: int
    section_heading: str | None = None
    char_start: int
    char_end: int
    text: str


class RetrievedChunk(BaseModel):
    """Chunk returned by BM25, vector, or hybrid RRF retrieval."""

    chunk: ChunkRecord
    rank: int
    bm25_rank: int | None = None
    bm25_score: float | None = None
    vector_rank: int | None = None
    vector_score: float | None = None
    rrf_score: float | None = None
    final_score: float


class Citation(BaseModel):
    """Verified citation linking an inline [index] reference to a retrieved chunk."""

    index: int
    chunk_id: str
    doc_id: str
    filename: str
    page_number: int
    section_heading: str | None = None
    excerpt: str


class AskRequest(BaseModel):
    """User question request payload for POST /api/ask."""

    question: str = Field(min_length=1)
    conversation_id: str | None = None
    retrieval_mode: Literal["hybrid", "bm25", "vector"] = "hybrid"
    top_k: int = Field(default=5, ge=1, le=15)
    model: str | None = None


class AskResponse(BaseModel):
    """Grounded RAG answer with verified citations and retrieval telemetry."""

    conversation_id: str
    message_id: str
    question: str
    answer: str
    abstained: bool
    abstain_reason: str | None = None
    citations: list[Citation] = Field(default_factory=list)
    hallucinated_citations: list[str] = Field(default_factory=list)
    retrieved_chunks: list[RetrievedChunk] = Field(default_factory=list)
    retrieval_mode: Literal["hybrid", "bm25", "vector"]
    model: str
    latency_ms: int
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    created_at: str


class ConversationSummary(BaseModel):
    """Conversation list item for the chat sidebar."""

    id: str
    title: str
    message_count: int
    created_at: str
    updated_at: str


class RagEvalRequest(BaseModel):
    """Request payload for triggering a RAG evaluation run."""

    model: str | None = None
    retrieval_mode: Literal["hybrid", "bm25", "vector"] = "hybrid"
    chunk_strategy: Literal["paragraph", "fixed"] = "paragraph"
    top_k: int = Field(default=5, ge=1, le=15)
    mode: Literal["mock", "live"] = "mock"
    max_cost_usd: float | None = None


class ModelInfo(BaseModel):
    """Supported OpenRouter chat model metadata."""

    id: str
    label: str
    prompt_per_1m_usd: float
    completion_per_1m_usd: float
