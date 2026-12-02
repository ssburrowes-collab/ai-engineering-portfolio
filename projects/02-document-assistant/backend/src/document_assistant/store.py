"""SQLite storage for documents, chunks, FTS5 BM25 index, and chat history."""

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
from typing import Literal
import uuid

from document_assistant.chunker import RawChunk
from document_assistant.embedder import pack_vector, unpack_vector
from document_assistant.models import (
    AskResponse,
    ChunkRecord,
    Citation,
    ConversationSummary,
    DocumentRecord,
    RetrievedChunk,
)

_FTS_TOKEN_RE = re.compile(r"[a-zA-Z0-9]+")
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "do", "does", "for",
    "from", "how", "i", "in", "is", "it", "of", "on", "or", "s", "t",
    "that", "the", "this", "to", "what", "when", "where", "which", "who",
    "why", "with", "you",
}


def sanitize_fts_query(query: str) -> str:
    """Convert arbitrary user text into a safe SQLite FTS5 OR query."""
    raw_tokens = [tok.lower() for tok in _FTS_TOKEN_RE.findall(query)]
    if not raw_tokens:
        return ""
    filtered = [t for t in raw_tokens if t not in _STOPWORDS]
    tokens = filtered if filtered else raw_tokens
    seen: set[str] = set()
    unique: list[str] = []
    for t in tokens:
        if t not in seen:
            seen.add(t)
            unique.append(f'"{t}"')
    return " OR ".join(unique[:24])


class RagStore:
    """Persists documents, chunks, FTS5 index, and conversations in SQLite."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def init_schema(self) -> None:
        """Create documents, chunks, chunks_fts, conversations, and messages tables."""
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    page_count INTEGER NOT NULL,
                    chunk_strategy TEXT NOT NULL,
                    chunk_size INTEGER NOT NULL,
                    chunk_overlap INTEGER NOT NULL,
                    embedding_model TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    chunk_index INTEGER NOT NULL,
                    page_number INTEGER NOT NULL,
                    section_heading TEXT,
                    char_start INTEGER NOT NULL,
                    char_end INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    embedding_blob BLOB,
                    embedding_dim INTEGER NOT NULL
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                    chunk_id UNINDEXED,
                    doc_id UNINDEXED,
                    section_heading,
                    text,
                    tokenize='porter unicode61'
                );

                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                    question TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    abstained INTEGER NOT NULL,
                    abstain_reason TEXT,
                    citations_json TEXT NOT NULL,
                    hallucinated_citations_json TEXT NOT NULL,
                    retrieved_chunks_json TEXT NOT NULL,
                    retrieval_mode TEXT NOT NULL,
                    model TEXT NOT NULL,
                    latency_ms INTEGER NOT NULL,
                    prompt_tokens INTEGER NOT NULL,
                    completion_tokens INTEGER NOT NULL,
                    cost_usd REAL NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    def add_document_with_chunks(
        self,
        *,
        filename: str,
        mime_type: str,
        page_count: int,
        chunk_strategy: Literal["paragraph", "fixed"],
        chunk_size: int,
        chunk_overlap: int,
        embedding_model: str,
        chunks: list[RawChunk],
        vectors: list[list[float]],
    ) -> DocumentRecord:
        """Atomically insert a document, its chunks, and its FTS5 entries."""
        if len(chunks) != len(vectors):
            raise ValueError(
                f"Chunk count ({len(chunks)}) does not match vector count ({len(vectors)})."
            )
        self.init_schema()
        doc_id = uuid.uuid4().hex[:12]
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO documents (
                    id, filename, mime_type, page_count,
                    chunk_strategy, chunk_size, chunk_overlap,
                    embedding_model, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_id,
                    filename,
                    mime_type,
                    page_count,
                    chunk_strategy,
                    chunk_size,
                    chunk_overlap,
                    embedding_model,
                    now,
                ),
            )
            for raw_chunk, vec in zip(chunks, vectors, strict=True):
                chunk_id = f"{doc_id}_{raw_chunk.chunk_index}"
                blob = pack_vector(vec) if vec else None
                conn.execute(
                    """
                    INSERT INTO chunks (
                        id, doc_id, chunk_index, page_number, section_heading,
                        char_start, char_end, text, embedding_blob, embedding_dim
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        chunk_id,
                        doc_id,
                        raw_chunk.chunk_index,
                        raw_chunk.page_number,
                        raw_chunk.section_heading,
                        raw_chunk.char_start,
                        raw_chunk.char_end,
                        raw_chunk.text,
                        blob,
                        len(vec),
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO chunks_fts (chunk_id, doc_id, section_heading, text)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        chunk_id,
                        doc_id,
                        raw_chunk.section_heading or "",
                        raw_chunk.text,
                    ),
                )

        return DocumentRecord(
            id=doc_id,
            filename=filename,
            mime_type=mime_type,
            page_count=page_count,
            chunk_strategy=chunk_strategy,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            chunk_count=len(chunks),
            embedding_model=embedding_model,
            created_at=now,
        )

    def list_documents(self) -> list[DocumentRecord]:
        """List all indexed documents ordered newest first."""
        self.init_schema()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT d.*, COUNT(c.id) AS chunk_count
                FROM documents d
                LEFT JOIN chunks c ON c.doc_id = d.id
                GROUP BY d.id
                ORDER BY d.created_at DESC, d.rowid DESC
                """
            ).fetchall()
        return [
            DocumentRecord(
                id=r["id"],
                filename=r["filename"],
                mime_type=r["mime_type"],
                page_count=r["page_count"],
                chunk_strategy=r["chunk_strategy"],
                chunk_size=r["chunk_size"],
                chunk_overlap=r["chunk_overlap"],
                chunk_count=int(r["chunk_count"]),
                embedding_model=r["embedding_model"],
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def get_document(self, doc_id: str) -> DocumentRecord | None:
        self.init_schema()
        with self._connect() as conn:
            r = conn.execute(
                """
                SELECT d.*, COUNT(c.id) AS chunk_count
                FROM documents d
                LEFT JOIN chunks c ON c.doc_id = d.id
                WHERE d.id = ?
                GROUP BY d.id
                """,
                (doc_id,),
            ).fetchone()
        if r is None:
            return None
        return DocumentRecord(
            id=r["id"],
            filename=r["filename"],
            mime_type=r["mime_type"],
            page_count=r["page_count"],
            chunk_strategy=r["chunk_strategy"],
            chunk_size=r["chunk_size"],
            chunk_overlap=r["chunk_overlap"],
            chunk_count=int(r["chunk_count"]),
            embedding_model=r["embedding_model"],
            created_at=r["created_at"],
        )

    def get_chunks_for_document(self, doc_id: str) -> list[ChunkRecord]:
        self.init_schema()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.*, d.filename
                FROM chunks c
                JOIN documents d ON d.id = c.doc_id
                WHERE c.doc_id = ?
                ORDER BY c.chunk_index ASC
                """,
                (doc_id,),
            ).fetchall()
        return [
            ChunkRecord(
                id=r["id"],
                doc_id=r["doc_id"],
                filename=r["filename"],
                chunk_index=r["chunk_index"],
                page_number=r["page_number"],
                section_heading=r["section_heading"],
                char_start=r["char_start"],
                char_end=r["char_end"],
                text=r["text"],
            )
            for r in rows
        ]

    def delete_document(self, doc_id: str) -> bool:
        """Delete a document, its chunks, and its FTS5 entries atomically."""
        self.init_schema()
        with self._connect() as conn:
            conn.execute("DELETE FROM chunks_fts WHERE doc_id = ?", (doc_id,))
            cur = conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
            return cur.rowcount > 0

    def search_fts(self, query: str, limit: int = 20) -> list[tuple[ChunkRecord, float]]:
        """Run BM25 lexical search over chunks_fts, returning higher-is-better scores."""
        self.init_schema()
        fts_q = sanitize_fts_query(query)
        if not fts_q:
            return []
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.*, d.filename, bm25(chunks_fts) AS raw_bm25
                FROM chunks_fts
                JOIN chunks c ON c.id = chunks_fts.chunk_id
                JOIN documents d ON d.id = c.doc_id
                WHERE chunks_fts MATCH ?
                ORDER BY raw_bm25 ASC
                LIMIT ?
                """,
                (fts_q, limit),
            ).fetchall()
        results: list[tuple[ChunkRecord, float]] = []
        for r in rows:
            chunk = ChunkRecord(
                id=r["id"],
                doc_id=r["doc_id"],
                filename=r["filename"],
                chunk_index=r["chunk_index"],
                page_number=r["page_number"],
                section_heading=r["section_heading"],
                char_start=r["char_start"],
                char_end=r["char_end"],
                text=r["text"],
            )
            # SQLite bm25() is negative (more negative = better match); negate to positive
            score = max(0.0001, -float(r["raw_bm25"]))
            results.append((chunk, score))
        return results

    def iter_chunks_with_embeddings(
        self, embedding_model: str
    ) -> list[tuple[ChunkRecord, list[float]]]:
        """Return chunks and unpacked float32 vectors matching embedding_model."""
        self.init_schema()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.*, d.filename
                FROM chunks c
                JOIN documents d ON d.id = c.doc_id
                WHERE d.embedding_model = ? AND c.embedding_blob IS NOT NULL
                """,
                (embedding_model,),
            ).fetchall()
        out: list[tuple[ChunkRecord, list[float]]] = []
        for r in rows:
            chunk = ChunkRecord(
                id=r["id"],
                doc_id=r["doc_id"],
                filename=r["filename"],
                chunk_index=r["chunk_index"],
                page_number=r["page_number"],
                section_heading=r["section_heading"],
                char_start=r["char_start"],
                char_end=r["char_end"],
                text=r["text"],
            )
            out.append((chunk, unpack_vector(r["embedding_blob"])))
        return out

    def save_message(self, resp: AskResponse) -> None:
        """Upsert conversation and insert the Q&A turn into messages."""
        self.init_schema()
        title = resp.question.strip()[:80] or "New Conversation"
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT id FROM conversations WHERE id = ?", (resp.conversation_id,)
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO conversations (id, title, created_at, updated_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (resp.conversation_id, title, resp.created_at, resp.created_at),
                )
            else:
                conn.execute(
                    "UPDATE conversations SET updated_at = ? WHERE id = ?",
                    (resp.created_at, resp.conversation_id),
                )
            conn.execute(
                """
                INSERT INTO messages (
                    id, conversation_id, question, answer, abstained, abstain_reason,
                    citations_json, hallucinated_citations_json, retrieved_chunks_json,
                    retrieval_mode, model, latency_ms, prompt_tokens, completion_tokens,
                    cost_usd, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    resp.message_id,
                    resp.conversation_id,
                    resp.question,
                    resp.answer,
                    1 if resp.abstained else 0,
                    resp.abstain_reason,
                    json.dumps([c.model_dump() for c in resp.citations]),
                    json.dumps(resp.hallucinated_citations),
                    json.dumps([rc.model_dump() for rc in resp.retrieved_chunks]),
                    resp.retrieval_mode,
                    resp.model,
                    resp.latency_ms,
                    resp.prompt_tokens,
                    resp.completion_tokens,
                    resp.cost_usd,
                    resp.created_at,
                ),
            )

    def list_conversations(self) -> list[ConversationSummary]:
        self.init_schema()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.*, COUNT(m.id) AS msg_count
                FROM conversations c
                LEFT JOIN messages m ON m.conversation_id = c.id
                GROUP BY c.id
                ORDER BY c.updated_at DESC, c.rowid DESC
                """
            ).fetchall()
        return [
            ConversationSummary(
                id=r["id"],
                title=r["title"],
                message_count=int(r["msg_count"]),
                created_at=r["created_at"],
                updated_at=r["updated_at"],
            )
            for r in rows
        ]

    def get_conversation(
        self, conversation_id: str
    ) -> tuple[ConversationSummary, list[AskResponse]] | None:
        self.init_schema()
        with self._connect() as conn:
            crow = conn.execute(
                "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
            ).fetchone()
            if crow is None:
                return None
            mrows = conn.execute(
                "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at ASC, rowid ASC",
                (conversation_id,),
            ).fetchall()

        messages = [
            AskResponse(
                conversation_id=r["conversation_id"],
                message_id=r["id"],
                question=r["question"],
                answer=r["answer"],
                abstained=bool(r["abstained"]),
                abstain_reason=r["abstain_reason"],
                citations=[Citation.model_validate(c) for c in json.loads(r["citations_json"])],
                hallucinated_citations=json.loads(r["hallucinated_citations_json"]),
                retrieved_chunks=[
                    RetrievedChunk.model_validate(rc)
                    for rc in json.loads(r["retrieved_chunks_json"])
                ],
                retrieval_mode=r["retrieval_mode"],
                model=r["model"],
                latency_ms=r["latency_ms"],
                prompt_tokens=r["prompt_tokens"],
                completion_tokens=r["completion_tokens"],
                cost_usd=r["cost_usd"],
                created_at=r["created_at"],
            )
            for r in mrows
        ]
        summary = ConversationSummary(
            id=crow["id"],
            title=crow["title"],
            message_count=len(messages),
            created_at=crow["created_at"],
            updated_at=crow["updated_at"],
        )
        return summary, messages

    def counts(self) -> tuple[int, int]:
        """Return (document_count, chunk_count)."""
        self.init_schema()
        with self._connect() as conn:
            d_cnt = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
            c_cnt = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        return int(d_cnt), int(c_cnt)
