"""BM25, dense vector cosine, and Reciprocal Rank Fusion (RRF) hybrid retriever."""

from typing import Literal

from pydantic import BaseModel

from document_assistant.embedder import EmbedderProtocol, cosine_similarity
from document_assistant.models import ChunkRecord, RetrievedChunk
from document_assistant.store import RagStore

RRF_K = 60
ABSTENTION_COSINE_FLOOR = 0.25


class RetrievalResult(BaseModel):
    """Ranked retrieved chunks plus telemetry for pre-abstention and cost tracking."""

    mode: Literal["hybrid", "bm25", "vector"]
    chunks: list[RetrievedChunk]
    bm25_hit_count: int = 0
    max_vector_score: float | None = None
    embedding_prompt_tokens: int = 0
    embedding_cost_usd: float = 0.0


def should_pre_abstain(result: RetrievalResult) -> tuple[bool, str | None]:
    """Return (True, reason) when retrieved evidence is clearly insufficient."""
    if not result.chunks:
        return True, "No matching chunks were found in the indexed documents."
    if (
        result.mode in ("vector", "hybrid")
        and result.bm25_hit_count == 0
        and result.max_vector_score is not None
        and result.max_vector_score < ABSTENTION_COSINE_FLOOR
    ):
        return (
            True,
            (
                f"Top vector similarity ({result.max_vector_score:.2f}) is below "
                f"threshold ({ABSTENTION_COSINE_FLOOR:.2f}) with zero lexical matches."
            ),
        )
    return False, None


def retrieve_chunks(
    store: RagStore,
    embedder: EmbedderProtocol,
    query: str,
    *,
    mode: Literal["hybrid", "bm25", "vector"] = "hybrid",
    top_k: int = 5,
) -> RetrievalResult:
    """Retrieve top_k chunks using bm25, vector cosine, or hybrid RRF."""
    candidate_k = max(20, top_k * 4)

    bm25_hits: list[tuple[ChunkRecord, float]] = []
    if mode in ("bm25", "hybrid"):
        bm25_hits = store.search_fts(query, limit=candidate_k)

    vector_hits: list[tuple[ChunkRecord, float]] = []
    embed_tokens = 0
    embed_cost = 0.0
    max_vec_score: float | None = None
    if mode in ("vector", "hybrid"):
        q_res = embedder.embed_texts([query])
        embed_tokens = q_res.prompt_tokens
        embed_cost = q_res.cost_usd
        q_vec = q_res.vectors[0] if q_res.vectors else []
        candidates = store.iter_chunks_with_embeddings(embedder.model_name)
        scored: list[tuple[ChunkRecord, float]] = []
        for chunk, vec in candidates:
            sim = cosine_similarity(q_vec, vec)
            scored.append((chunk, sim))
        scored.sort(key=lambda item: item[1], reverse=True)
        vector_hits = scored[:candidate_k]
        if vector_hits:
            max_vec_score = vector_hits[0][1]

    if mode == "bm25":
        out = [
            RetrievedChunk(
                chunk=chunk,
                rank=idx,
                bm25_rank=idx,
                bm25_score=score,
                final_score=score,
            )
            for idx, (chunk, score) in enumerate(bm25_hits[:top_k], start=1)
        ]
        return RetrievalResult(
            mode=mode,
            chunks=out,
            bm25_hit_count=len(bm25_hits),
            max_vector_score=None,
        )

    if mode == "vector":
        out = [
            RetrievedChunk(
                chunk=chunk,
                rank=idx,
                vector_rank=idx,
                vector_score=score,
                final_score=score,
            )
            for idx, (chunk, score) in enumerate(vector_hits[:top_k], start=1)
        ]
        return RetrievalResult(
            mode=mode,
            chunks=out,
            bm25_hit_count=0,
            max_vector_score=max_vec_score,
            embedding_prompt_tokens=embed_tokens,
            embedding_cost_usd=embed_cost,
        )

    # Hybrid Reciprocal Rank Fusion
    by_id: dict[str, dict] = {}
    for rank_idx, (chunk, score) in enumerate(bm25_hits, start=1):
        entry = by_id.setdefault(
            chunk.id,
            {
                "chunk": chunk,
                "bm25_rank": None,
                "bm25_score": None,
                "vector_rank": None,
                "vector_score": None,
                "rrf": 0.0,
            },
        )
        entry["bm25_rank"] = rank_idx
        entry["bm25_score"] = score
        entry["rrf"] += 1.0 / float(RRF_K + rank_idx)

    for rank_idx, (chunk, score) in enumerate(vector_hits, start=1):
        entry = by_id.setdefault(
            chunk.id,
            {
                "chunk": chunk,
                "bm25_rank": None,
                "bm25_score": None,
                "vector_rank": None,
                "vector_score": None,
                "rrf": 0.0,
            },
        )
        entry["vector_rank"] = rank_idx
        entry["vector_score"] = score
        entry["rrf"] += 1.0 / float(RRF_K + rank_idx)

    fused = sorted(by_id.values(), key=lambda e: e["rrf"], reverse=True)[:top_k]
    out = [
        RetrievedChunk(
            chunk=e["chunk"],
            rank=idx,
            bm25_rank=e["bm25_rank"],
            bm25_score=e["bm25_score"],
            vector_rank=e["vector_rank"],
            vector_score=e["vector_score"],
            rrf_score=e["rrf"],
            final_score=e["rrf"],
        )
        for idx, e in enumerate(fused, start=1)
    ]
    return RetrievalResult(
        mode=mode,
        chunks=out,
        bm25_hit_count=len(bm25_hits),
        max_vector_score=max_vec_score,
        embedding_prompt_tokens=embed_tokens,
        embedding_cost_usd=embed_cost,
    )
