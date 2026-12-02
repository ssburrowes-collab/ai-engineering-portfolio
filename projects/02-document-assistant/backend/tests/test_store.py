from pathlib import Path

from document_assistant.chunker import RawChunk
from document_assistant.models import AskResponse
from document_assistant.store import RagStore, sanitize_fts_query


def test_sanitize_fts_query_handles_punctuation_and_operators() -> None:
    q = sanitize_fts_query('What\'s the SLA for P1-critical (24/7): "API" *error*?')
    assert q != ""
    assert "*" not in q and ":" not in q and "(" not in q
    assert sanitize_fts_query("   --- !!! ") == ""


def test_store_document_fts5_search_and_atomic_delete(tmp_path: Path) -> None:
    store = RagStore(tmp_path / "rag.db")
    store.init_schema()
    doc = store.add_document_with_chunks(
        filename="sla.md",
        mime_type="text/markdown",
        page_count=1,
        chunk_strategy="paragraph",
        chunk_size=800,
        chunk_overlap=150,
        embedding_model="mock-hash-128",
        chunks=[
            RawChunk(
                chunk_index=0,
                page_number=1,
                section_heading="Incident SLA",
                char_start=0,
                char_end=70,
                text="P1-critical API outages have a 15-minute response SLA 24/7.",
            )
        ],
        vectors=[[1.0, 0.0]],
    )
    assert store.counts() == (1, 1)
    hits = store.search_fts('What\'s the SLA for P1-critical (24/7): "API" *error*?', limit=5)
    assert len(hits) == 1
    assert hits[0][0].doc_id == doc.id
    assert hits[0][1] > 0.0

    assert len(store.iter_chunks_with_embeddings("mock-hash-128")) == 1
    assert len(store.iter_chunks_with_embeddings("openai/text-embedding-3-small")) == 0

    assert store.delete_document(doc.id) is True
    assert store.counts() == (0, 0)
    assert store.search_fts("P1-critical SLA", limit=5) == []


def test_store_conversations_and_messages(tmp_path: Path) -> None:
    store = RagStore(tmp_path / "rag.db")
    store.init_schema()
    resp = AskResponse(
        conversation_id="conv-1",
        message_id="msg-1",
        question="What is the P1 SLA?",
        answer="15 minutes [1].",
        abstained=False,
        citations=[],
        hallucinated_citations=[],
        retrieved_chunks=[],
        retrieval_mode="hybrid",
        model="google/gemini-2.5-flash",
        latency_ms=120,
        prompt_tokens=100,
        completion_tokens=20,
        cost_usd=0.0001,
        created_at="2026-12-02T10:00:00Z",
    )
    store.save_message(resp)
    convs = store.list_conversations()
    assert len(convs) == 1
    assert convs[0].message_count == 1
    loaded = store.get_conversation("conv-1")
    assert loaded is not None
    assert loaded[1][0].answer == "15 minutes [1]."
