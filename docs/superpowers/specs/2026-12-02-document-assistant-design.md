# Build 2: AI document assistant (Hybrid RAG) design

Date: 2026-12-02
Status: Approved

## Intent and the why

This document specifies Project 2 in `ai-engineering-portfolio/`: a full-stack Hybrid RAG Document Assistant (`projects/02-document-assistant/`) that plugs into the shared `packages/eval_harness/` package built in Project 1.

Basic RAG demos embed chunks into a vector store and print an unverified LLM answer. Production document assistants need four layers working together: clean multi-format ingestion with page-preserving chunking, hybrid retrieval combining lexical BM25 and dense vector search via Reciprocal Rank Fusion (RRF), deterministic citation verification with abstention when evidence is missing, and an evaluation benchmark that measures retrieval recall, MRR, citation validity, abstention accuracy, latency, and USD cost across retrieval modes and chunking strategies.

## Goals, non-goals, and anti-goals

### Goals

- Ingest text-based PDFs (up to 100 pages via `pymupdf`, preserving 1-indexed page numbers), Markdown (`.md`), and plain text (`.txt`) files up to 20 MB per upload. Reject image-only PDFs with zero extractable text or corrupted files with HTTP 400 (`IngestionError`).
- Support two selectable chunking strategies with configurable `chunk_size` (default `800` characters) and `chunk_overlap` (default `150` characters):
  - `paragraph` (default): splits on Markdown headings and paragraph boundaries, preserving the active `section_heading` and packing paragraphs up to `chunk_size` with overlap.
  - `fixed`: sliding character window of `chunk_size` with `chunk_overlap` stride.
- Dual-index every chunk in a single SQLite database (`projects/02-document-assistant/data/rag.db`):
  - SQLite FTS5 virtual table (`chunks_fts`) for BM25 lexical ranking, with query sanitization so user punctuation and operators (`-`, `:`, `"`, `*`, `^`, `(`, `)`) never trigger FTS5 syntax errors.
  - Dense embeddings stored as compact `float32` BLOBs in `chunks.embedding_blob`, computed via OpenRouter `openai/text-embedding-3-small` (`1536` dimensions, `$0.02` per 1M tokens, batched up to 64 chunks per request). Provide a deterministic offline hash-based `MockEmbedder` for zero-cost `pytest` runs and mock evals.
- Implement three selectable retrieval modes (`hybrid` default, `bm25`, `vector`) with configurable `top_k` (`1` to `15`, default `5`):
  - `bm25`: top `k` from SQLite FTS5 `bm25(chunks_fts)` (negated so higher means more relevant).
  - `vector`: top `k` by exact cosine similarity over `float32` BLOB vectors.
  - `hybrid`: fetch top `max(20, top_k * 4)` candidates from both `bm25` and `vector`, fuse rankings with Reciprocal Rank Fusion (`rrf_score = sum(1 / (60 + rank_i))`), and return top `k` with full per-chunk score telemetry (`bm25_rank`, `bm25_score`, `vector_rank`, `vector_score`, `rrf_score`).
- Generate grounded answers via OpenRouter (`google/gemini-2.5-flash` default; `openai/gpt-4o-mini` and `google/gemini-2.5-flash-lite` selectable):
  - Pass numbered retrieved chunks (`[1]`, `[2]`, ...) with filename, page number, and section heading.
  - Require strict JSON output: `{"answer": str, "cited_chunk_ids": list[str], "abstained": bool, "abstain_reason": str | None}` (falling back to `json_object` if a provider rejects `json_schema`, plus one corrective retry on malformed JSON).
  - Pre-generation abstention short-circuit: if zero chunks are retrieved, or if dense vectors are active (`vector`/`hybrid`) and top cosine similarity `< 0.25` with zero BM25 matches, return `abstained=True` ("Not found in the indexed documents.") before calling the LLM (`$0.00` generation cost).
  - Deterministic post-generation citation verification (`citation_verifier.py`): check every `[n]` bracket citation in `answer` is within `1..len(retrieved)` and every `cited_chunk_ids` entry belongs to the retrieved chunk IDs; flag any invalid reference as `HALLUCINATED_CITATION` and strip invalid IDs from the returned `citations` list.
- Persist chat history (`conversations`, `messages`) in SQLite so users can browse past Q&A threads and inspect cited chunks.
- Generate a deterministic synthetic company knowledge corpus (`projects/02-document-assistant/dataset/generate_corpus.py`, seed `42`):
  - 6 realistic multi-page company documents (mix of generated PDFs via `reportlab` and Markdown files): Employee Handbook and PTO Policy, Security and Incident Response Policy, Engineering Onboarding Runbook, Expense and Travel Policy, Customer SLA and Support Guide, and Q3 Product and Pricing FAQ.
  - 20-question golden Q&A evaluation set (`golden_qa.json`): 16 answerable questions (spanning exact-keyword code/SLA lookups, semantic paraphrases, and multi-section synthesis) plus 4 out-of-scope unanswerable questions (`should_abstain: true`).
- Benchmark retrieval and generation through `packages/eval_harness/`:
  - Compare `bm25` vs `vector` vs `hybrid` (and `paragraph` vs `fixed` chunking) with zero-cost `mock` mode and budget-capped `live` mode (`max_cost_usd=0.25` default).
- Provide a React + Vite + TypeScript UI with 3 views (Documents and Ingestion with one-click Load Demo Corpus, Ask and Inspect RAG Chat with clickable `[n]` citation chips and a right-hand Source Chunk Inspector, and Eval Dashboard).

### Non-goals

- User authentication, role-based access control, or multi-tenant document isolation.
- OCR on scanned image-only PDFs (users receive a clear HTTP 400 message when a PDF contains no extractable text).
- External vector database servers (Qdrant, Milvus, pgvector, Docker Compose).
- Token-by-token SSE streaming (synchronous JSON responses keep deterministic citation verification atomic before rendering).

### Anti-goals

- Building a single-mode vector chatbot without BM25/hybrid benchmarking.
- Displaying unverified LLM citations that do not map to retrieved chunks.
- Spending OpenRouter credits inside automated `pytest` suites.
- Adding heavy C++ native dependencies that risk Windows Python 3.14 wheel failures.

## Constraints

- Host environment: Windows 11 with `uv`, Python 3.14 (`requires-python = ">=3.12"`), Node 24 (`npm.cmd` and `npx.cmd` in PowerShell), Git.
- Zero external OS binaries: `pymupdf` for PDF text extraction, `reportlab` for generating synthetic PDF corpus documents, stdlib `sqlite3` with compiled-in FTS5 for lexical indexing, `struct`/`math` (or pure-Python array math) for `float32` cosine similarity.
- OpenRouter API (`https://openrouter.ai/api/v1`) via `openai` Python SDK (`client.embeddings.create` and `client.chat.completions.create`). Remaining credit budget is about `$1.34`; enforce `max_cost_usd=0.25` default on live evals and zero live calls in `pytest`.
- Security: `.env` stays gitignored; `OPENROUTER_API_KEY` is never logged or returned in API responses; uploaded file paths and `prompt_version` strings are validated against traversal.
- Frontend reliability guardrails carried over from Build 1: wrap `<main>` in an `ErrorBoundary`, check `typeof x === "number"` before every `.toFixed(...)`, and guard async fetches against out-of-order responses.

## Approaches considered

1. Approach A (Selected): SQLite FTS5 (BM25) + OpenRouter embeddings (`openai/text-embedding-3-small`) stored as `float32` BLOBs in SQLite + Reciprocal Rank Fusion + FastAPI + React/Vite/TypeScript. Zero external daemons, zero Windows C++ wheel risk, transparent BM25 vs vector vs hybrid score inspection, and pennies per full corpus index.
2. Approach B: Embedded vector database (ChromaDB or Qdrant local) + in-memory BM25 + OpenRouter embeddings. Adds a named vector store library at the cost of heavier dependencies and Python 3.14 Windows wheel risk (`onnxruntime`/`hnswlib`).
3. Approach C: Local CPU embeddings (`fastembed`/`sentence-transformers`) + SQLite + OpenRouter generation. Zero embedding API cost, but requires 100 MB to 500 MB local model downloads and slower CPU indexing on laptops.

## Architecture and contracts

### Directory layout

```text
projects/02-document-assistant/
├── README.md
├── data/                         # Gitignored runtime rag.db and uploaded source files
├── dataset/
│   ├── generate_corpus.py        # Deterministic 6-doc corpus + 20-question golden_qa.json
│   ├── manifest.json
│   ├── docs/                     # 6 generated PDF and Markdown company documents
│   └── golden_qa.json
├── backend/
│   ├── pyproject.toml            # Workspace member depending on eval-harness
│   ├── prompts/
│   │   └── rag_v1.txt
│   ├── src/
│   │   └── document_assistant/
│   │       ├── __init__.py
│   │       ├── config.py         # Settings loading root .env
│   │       ├── models.py         # Pydantic v2 domain and API schemas
│   │       ├── chunker.py        # PDF/MD/TXT text extraction + paragraph/fixed chunkers
│   │       ├── embedder.py       # EmbedderProtocol + OpenRouterEmbedder + MockEmbedder
│   │       ├── store.py          # SQLite documents, chunks, chunks_fts, conversations, messages
│   │       ├── retriever.py      # bm25, vector cosine, and hybrid RRF retrieval
│   │       ├── generator.py      # OpenRouter RAG generator + MockGenerator + citation verifier
│   │       ├── eval_suite.py     # Golden Q&A loader, RAG scorer, and eval_harness runner
│   │       ├── cli.py            # CLI for evals (bm25/vector/hybrid) and run comparisons
│   │       └── api.py            # FastAPI endpoints + static frontend/dist serving
│   └── tests/
└── frontend/
    ├── package.json
    ├── vite.config.ts            # Proxies /api to http://127.0.0.1:8002
    └── src/
        ├── api.ts
        ├── types.ts
        ├── styles.css
        ├── App.tsx
        └── components/
            ├── ErrorBoundary.tsx
            ├── DocumentsView.tsx
            ├── AskView.tsx
            └── EvalDashboardView.tsx
```

### Data models

Core Pydantic v2 models in `projects/02-document-assistant/backend/src/document_assistant/models.py`:

- `DocumentRecord`: `id: str`, `filename: str`, `mime_type: str`, `page_count: int`, `chunk_strategy: Literal["paragraph", "fixed"]`, `chunk_size: int`, `chunk_overlap: int`, `chunk_count: int`, `embedding_model: str`, `created_at: str`
- `ChunkRecord`: `id: str`, `doc_id: str`, `filename: str`, `chunk_index: int`, `page_number: int`, `section_heading: str | None`, `char_start: int`, `char_end: int`, `text: str`
- `RetrievedChunk`: `chunk: ChunkRecord`, `rank: int`, `bm25_rank: int | None`, `bm25_score: float | None`, `vector_rank: int | None`, `vector_score: float | None`, `rrf_score: float | None`, `final_score: float`
- `Citation`: `index: int`, `chunk_id: str`, `doc_id: str`, `filename: str`, `page_number: int`, `section_heading: str | None`, `excerpt: str`
- `AskRequest`: `question: str`, `conversation_id: str | None = None`, `retrieval_mode: Literal["hybrid", "bm25", "vector"] = "hybrid"`, `top_k: int = Field(default=5, ge=1, le=15)`, `model: str | None = None`
- `AskResponse`: `conversation_id: str`, `message_id: str`, `question: str`, `answer: str`, `abstained: bool`, `abstain_reason: str | None`, `citations: list[Citation]`, `hallucinated_citations: list[str]`, `retrieved_chunks: list[RetrievedChunk]`, `retrieval_mode: Literal["hybrid", "bm25", "vector"]`, `model: str`, `latency_ms: int`, `prompt_tokens: int`, `completion_tokens: int`, `cost_usd: float`, `created_at: str`
- `ConversationSummary`: `id: str`, `title: str`, `message_count: int`, `created_at: str`, `updated_at: str`
- `RagEvalRequest`: `model: str | None = None`, `retrieval_mode: Literal["hybrid", "bm25", "vector"] = "hybrid"`, `chunk_strategy: Literal["paragraph", "fixed"] = "paragraph"`, `top_k: int = 5`, `mode: Literal["mock", "live"] = "mock"`, `max_cost_usd: float | None = None`

### SQLite schema

All tables live in `RAG_DB_PATH` (default `projects/02-document-assistant/data/rag.db`), alongside `eval_runs` and `eval_case_results` managed by `eval_harness.EvalStore`:

- `documents`: `id TEXT PRIMARY KEY`, `filename TEXT NOT NULL`, `mime_type TEXT NOT NULL`, `page_count INTEGER NOT NULL`, `chunk_strategy TEXT NOT NULL`, `chunk_size INTEGER NOT NULL`, `chunk_overlap INTEGER NOT NULL`, `embedding_model TEXT NOT NULL`, `created_at TEXT NOT NULL`.
- `chunks`: `id TEXT PRIMARY KEY`, `doc_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE`, `chunk_index INTEGER NOT NULL`, `page_number INTEGER NOT NULL`, `section_heading TEXT`, `char_start INTEGER NOT NULL`, `char_end INTEGER NOT NULL`, `text TEXT NOT NULL`, `embedding_blob BLOB`, `embedding_dim INTEGER NOT NULL`.
- `chunks_fts`: `CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(chunk_id UNINDEXED, doc_id UNINDEXED, section_heading, text, tokenize='porter unicode61')`. Kept synchronized on document insert and delete.
- `conversations`: `id TEXT PRIMARY KEY`, `title TEXT NOT NULL`, `created_at TEXT NOT NULL`, `updated_at TEXT NOT NULL`.
- `messages`: `id TEXT PRIMARY KEY`, `conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE`, `question TEXT NOT NULL`, `answer TEXT NOT NULL`, `abstained INTEGER NOT NULL`, `abstain_reason TEXT`, `citations_json TEXT NOT NULL`, `hallucinated_citations_json TEXT NOT NULL`, `retrieved_chunks_json TEXT NOT NULL`, `retrieval_mode TEXT NOT NULL`, `model TEXT NOT NULL`, `latency_ms INTEGER NOT NULL`, `prompt_tokens INTEGER NOT NULL`, `completion_tokens INTEGER NOT NULL`, `cost_usd REAL NOT NULL`, `created_at TEXT NOT NULL`.

### FastAPI endpoint contract

- `GET /api/health`: returns `{"status": "ok", "openrouter_configured": bool, "document_count": int, "chunk_count": int}`.
- `GET /api/models`: returns supported chat models (`google/gemini-2.5-flash`, `openai/gpt-4o-mini`, `google/gemini-2.5-flash-lite`), default model, and embedding model (`openai/text-embedding-3-small`).
- `POST /api/documents/upload`: sync endpoint (`def`, runs in worker threadpool) accepting multipart `file` plus optional `chunk_strategy`, `chunk_size`, `chunk_overlap`. Extracts text, chunks, embeds, stores in SQLite and `chunks_fts`, and returns `DocumentRecord`.
- `POST /api/documents/load-demo`: sync endpoint ingesting the 6 committed company documents from `dataset/docs/` (skipping already-loaded filenames unless `replace=true` query param is set), returning the list of `DocumentRecord`s.
- `GET /api/documents`: lists indexed `DocumentRecord` rows ordered newest first.
- `DELETE /api/documents/{doc_id}`: deletes document, cascades `chunks`, removes matching `chunks_fts` rows, returns `{"deleted": true}`.
- `GET /api/documents/{doc_id}/chunks`: returns `list[ChunkRecord]` ordered by `chunk_index` for inspection.
- `POST /api/ask`: sync endpoint (`def`) accepting `AskRequest`, running single-turn retrieval (filtering vector search to chunks matching the active `embedding_model`), abstention gate, grounded generation, and citation verification, persisting the turn into `conversations`/`messages` (using `conversation_id` to group saved turns in the UI), and returning `AskResponse`. When `OPENROUTER_API_KEY` is unset, falls back cleanly to `MockEmbedder` and `MockGenerator` for offline demos.
- `GET /api/conversations`: lists `ConversationSummary` rows ordered by `updated_at DESC`.
- `GET /api/conversations/{conversation_id}`: returns conversation metadata and chronological `list[AskResponse]` messages.
- `GET /api/evals/runs`, `GET /api/evals/runs/{run_id}`, `POST /api/evals/runs`, `GET /api/evals/compare`: standard `eval_harness` endpoints mirroring Build 1. Eval runs index the 6 `dataset/docs/` files into an isolated ephemeral SQLite DB (so user uploads in `rag.db` are never touched and `chunk_strategy` or `mock`/`live` embeddings never collide), while saving `eval_runs` and `eval_case_results` into `rag.db` via `EvalStore`.

In development, Vite serves on port 5174 and proxies `/api` to FastAPI on port 8002 (avoiding port collisions with Build 1 if both run simultaneously). When `projects/02-document-assistant/frontend/dist/` exists, FastAPI serves the built SPA directly.

### Evaluation scoring rules

Implemented in `projects/02-document-assistant/backend/src/document_assistant/eval_suite.py` using `packages/eval_harness/`:

- Each golden case in `dataset/golden_qa.json` specifies: `case_id`, `question`, `should_abstain: bool`, `expected_doc_filenames: list[str]`, `expected_evidence_terms: list[str]` (exact facts/numbers/terms that must appear in the retrieved chunks and grounded answer), and `tags: list[str]`.
- For answerable cases (`should_abstain == False`):
  - `recall_at_k`: `1.0` if at least one retrieved chunk comes from an `expected_doc_filenames` entry and contains at least half of `expected_evidence_terms` (case-insensitive), else `0.0`.
  - `mrr`: `1.0 / rank` of the first retrieved chunk matching the recall condition above, else `0.0`.
  - `citation_valid`: `1.0` if `len(hallucinated_citations) == 0` and `len(citations) >= 1` and `not abstained`, else `0.0`.
  - `abstention_correct`: `1.0` if `not abstained` else `0.0`.
  - `answer_coverage`: fraction of `expected_evidence_terms` present (case-insensitive normalized substring) in `answer`.
  - Overall case score: `0.35 * recall_at_k + 0.20 * mrr + 0.20 * citation_valid + 0.25 * answer_coverage`.
  - `passed = (score >= 0.75) and (abstention_correct == 1.0) and (citation_valid == 1.0)`.
- For unanswerable cases (`should_abstain == True`):
  - `abstention_correct`: `1.0` if `abstained` else `0.0`.
  - `citation_valid`: `1.0` if `len(hallucinated_citations) == 0` else `0.0`.
  - Overall case score: `1.0` if `abstained and len(hallucinated_citations) == 0` else `0.0`.
  - `passed = (score == 1.0)`.
- Suite `extra_metrics`: `mean_recall_at_k`, `mean_mrr`, `citation_validity_rate`, `abstention_accuracy`.

### Frontend views

Three tabs in the same clean, light neutral design language as Build 1:

1. Documents and Ingestion: Upload dropzone (`.pdf`, `.md`, `.txt`), chunking strategy selector (`paragraph` / `fixed`), `chunk_size` / `chunk_overlap` inputs, one-click `Load Demo Corpus` button, indexed documents table with chunk counts and Delete button, and a chunk preview drawer.
2. Ask and Inspect (RAG Chat): Conversation sidebar, question input bar with retrieval mode selector (`hybrid`, `bm25`, `vector`), `top_k` selector (`3`, `5`, `8`), and model picker. Answers render with clickable `[1]`, `[2]` citation chips and an `Abstained` badge when applicable. Clicking a citation chip highlights that exact chunk in the right-hand Source Inspector pane, showing filename, page number, section heading, BM25 rank, vector cosine score, RRF score, and full chunk text.
3. Eval Dashboard: Trigger `mock` or `live` eval runs across retrieval modes (`bm25`, `vector`, `hybrid`) and chunking strategies with `max_cost_usd` cap, view KPI cards (`Mean Score`, `Recall@k`, `MRR`, `Citation Validity`, `Abstention Accuracy`, `p50/p95 Latency`, `Total Cost`), budget-cap badges, run history table, and baseline vs candidate comparison diff table.

## Calls made by us

- Embedding model: `openai/text-embedding-3-small` via OpenRouter (`1536` dims, `$0.02 / 1M` tokens), with deterministic offline `MockEmbedder` for zero-cost tests.
- Default generation model: `google/gemini-2.5-flash` (with `openai/gpt-4o-mini` and `google/gemini-2.5-flash-lite` selectable).
- Chunking defaults: `paragraph` strategy, `800` characters per chunk, `150` character overlap.
- Hybrid fusion and abstention thresholds: RRF `k = 60`, `top_k = 5`, dense cosine abstention floor `0.25` when BM25 has zero lexical hits.
- Synthetic company corpus: 6 realistic PDF/Markdown documents + 20 golden Q&A cases (16 answerable, 4 unanswerable).
- Default dev ports: FastAPI `8002`, Vite `5174` (avoids colliding with Build 1 on `8000`/`8001` and `5173`).
- Eval isolation: eval runs index `dataset/docs/` into an ephemeral temp SQLite DB while saving run summaries and case results into `rag.db`, keeping user uploads untouched.
- Single-turn Q&A: `POST /api/ask` evaluates each question standalone (grouping saved turns under `conversation_id` in the UI) so retrieval and abstention stay deterministic.
- Offline fallback: when `OPENROUTER_API_KEY` is unset, upload and ask endpoints fall back to `MockEmbedder` and `MockGenerator`, and vector search filters chunks by matching `embedding_model`.

## What is left to the builder

- Exact CSS rules within the light neutral aesthetic.
- Internal React component decomposition and hook structure.
- Exact prompt prose inside `prompts/rag_v1.txt` enforcing the strict JSON output and citation rules.
- Exact prose of the 6 generated company documents in `dataset/generate_corpus.py`, provided every expected fact in `golden_qa.json` is grounded verbatim in its target document.
