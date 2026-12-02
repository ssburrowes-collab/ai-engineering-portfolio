from pathlib import Path
import pytest

from document_assistant.chunker import RawChunk
from document_assistant.embedder import MockEmbedder
from document_assistant.retriever import (
    ABSTENTION_COSINE_FLOOR,
    retrieve_chunks,
    should_pre_abstain,
)
from document_assistant.store import RagStore


def _seed_store(tmp_path: Path) -> tuple[RagStore, MockEmbedder]:
    store = RagStore(tmp_path / "rag.db")
    store.init_schema()
    emb = MockEmbedder()
    texts = [
        "Full-time employees accrue 20 days of PTO and may carry over 5 days.",
        "P1 critical production incidents require a 15-minute response SLA.",
        "Travel meals are reimbursed up to $75 per day with receipts.",
    ]
    vecs = emb.embed_texts(texts).vectors
    store.add_document_with_chunks(
        filename="policies.md",
        mime_type="text/markdown",
        page_count=1,
        chunk_strategy="paragraph",
        chunk_size=800,
        chunk_overlap=150,
        embedding_model=emb.model_name,
        chunks=[
            RawChunk(
                chunk_index=i,
                page_number=1,
                section_heading=f"Section {i + 1}",
                char_start=i * 100,
                char_end=(i + 1) * 100,
                text=t,
            )
            for i, t in enumerate(texts)
        ],
        vectors=vecs,
    )
    # Add a chunk with a different embedding_model to verify vector isolation
    store.add_document_with_chunks(
        filename="other_model.md",
        mime_type="text/markdown",
        page_count=1,
        chunk_strategy="paragraph",
        chunk_size=800,
        chunk_overlap=150,
        embedding_model="openai/text-embedding-3-small",
        chunks=[
            RawChunk(
                chunk_index=0,
                page_number=1,
                section_heading="Other",
                char_start=0,
                char_end=30,
                text="PTO carryover policy other model.",
            )
        ],
        vectors=[[1.0, 0.0]],
    )
    return store, emb


def test_bm25_vector_and_hybrid_retrieval(tmp_path: Path) -> None:
    store, emb = _seed_store(tmp_path)
    q = "How many PTO days can carry over?"

    r_bm25 = retrieve_chunks(store, emb, q, mode="bm25", top_k=2)
    assert len(r_bm25.chunks) >= 1
    assert "PTO" in r_bm25.chunks[0].chunk.text

    r_vec = retrieve_chunks(store, emb, q, mode="vector", top_k=3)
    assert all(rc.chunk.filename != "other_model.md" for rc in r_vec.chunks)
    assert "PTO" in r_vec.chunks[0].chunk.text

    r_hyb = retrieve_chunks(store, emb, q, mode="hybrid", top_k=2)
    assert r_hyb.chunks[0].rrf_score is not None
    assert "PTO" in r_hyb.chunks[0].chunk.text
    abstain, _ = should_pre_abstain(r_hyb)
    assert abstain is False


def test_pre_abstention_on_empty_or_low_cosine_with_no_bm25(tmp_path: Path) -> None:
    store, emb = _seed_store(tmp_path)
    res = retrieve_chunks(store, emb, "quantum banana telescope xylophone", mode="hybrid", top_k=3)
    abstain, reason = should_pre_abstain(res)
    assert abstain is True
    assert reason is not None
    assert ABSTENTION_COSINE_FLOOR == pytest.approx(0.25)
