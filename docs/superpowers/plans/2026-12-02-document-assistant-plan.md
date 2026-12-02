# Build 2: AI document assistant (Hybrid RAG) implementation plan

> For agentic workers: REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

Goal: Build Project 2 of `ai-engineering-portfolio`, a full-stack Hybrid RAG Document Assistant (`projects/02-document-assistant/`) combining SQLite FTS5 BM25, OpenRouter dense embeddings, Reciprocal Rank Fusion, deterministic citation verification, abstention, a 6-document / 20-question golden benchmark via `packages/eval_harness/`, and a React/Vite/TypeScript UI.

Architecture: `projects/02-document-assistant/backend` joins the root `uv` workspace alongside `packages/eval_harness`. Documents (PDF/MD/TXT) are extracted and chunked (`paragraph` or `fixed`), dual-indexed into SQLite FTS5 (`chunks_fts`) and `float32` embedding BLOBs (`openai/text-embedding-3-small`), retrieved via `bm25`, `vector`, or `hybrid` RRF (`k=60`), answered via `google/gemini-2.5-flash` with strict JSON and deterministic citation checks, and served by FastAPI alongside the built React SPA.

Tech Stack: Python 3.14 (`requires-python >= 3.12`), `uv`, FastAPI, Pydantic v2, `openai` SDK, `pymupdf`, `reportlab`, stdlib `sqlite3` (FTS5), `pytest`, React 18, Vite, TypeScript, Vitest, Testing Library.

Spec: [2026-12-02-document-assistant-design.md](../../specs/2026-12-02-document-assistant-design.md)

## Global constraints

- Windows 11 host; `requires-python = ">=3.12"`; invoke Node tools via `npm.cmd` and `npx.cmd` in PowerShell.
- Zero external OS binaries (no Docker, no Poppler, no Tesseract, no external vector DB daemon).
- OpenRouter (`https://openrouter.ai/api/v1`) via `openai` Python SDK; `.env` and `projects/02-document-assistant/data/` stay gitignored; `OPENROUTER_API_KEY` is never logged or returned by any API endpoint.
- Default embedding model `openai/text-embedding-3-small` (`1536` dims, `$0.02 / 1M` tokens, batched up to 64 chunks); default chat model `google/gemini-2.5-flash` (plus `openai/gpt-4o-mini` and `google/gemini-2.5-flash-lite`).
- Supported uploads: text-based PDF (1 to 100 pages via `pymupdf`), `.md`, and `.txt`, max 20 MB; reject image-only PDFs (zero extractable text), encrypted/corrupted PDFs, and oversized files with HTTP 400/413 `IngestionError`.
- Chunking defaults: `paragraph` strategy (plus `fixed`), `chunk_size=800`, `chunk_overlap=150`.
- Hybrid retrieval: RRF `k=60`, default `top_k=5`, cosine abstention floor `0.25` when BM25 has zero hits; vector search strictly filters by active `embedding_model`.
- Eval isolation: eval runs index the 6 demo docs into an ephemeral temporary SQLite DB while saving `eval_runs` and `eval_case_results` into `rag.db`; `passed = (score >= 0.75) and abstention_correct and citation_valid` (answerable) or `abstained and no hallucinated citations` (unanswerable); default live cost cap `max_cost_usd=0.25`; zero live API calls in `pytest`.
- Dev ports: FastAPI `8002`, Vite `5174`. Frontend wraps `<main>` in `ErrorBoundary` and guards every `.toFixed(...)` with `typeof x === "number"`.

## Review focus

1. Image-only PDFs (zero extractable text), corrupted/encrypted PDFs, >100 pages, or >20 MB uploads must raise HTTP 400/413 `IngestionError`, never unhandled `pymupdf` exceptions (pinned in Task 1).
2. Punctuation and operator-heavy queries (`"What's the SLA for P1-critical (24/7): \"API\" *error*?"`) must be sanitized before FTS5 `MATCH` so `sqlite3.OperationalError` never occurs (pinned in Task 3).
3. Mixed `embedding_model` rows (`mock` vs `openai/text-embedding-3-small`) and deleted documents must never leak into vector or BM25 results (pinned in Tasks 3 and 4).
4. Hallucinated `[99]` bracket references or unknown `chunk_id`s from the LLM must be flagged in `hallucinated_citations` and excluded from verified `citations`; pre-abstention must short-circuit before calling the LLM at `$0.00` (pinned in Task 5).
5. Undefined numeric fields or out-of-order async UI requests must be guarded by `typeof x === "number"`, `ErrorBoundary`, and sequence/`AbortController` checks (pinned in Task 8).

---

### Task 1: Workspace registration, config, Pydantic models, and PDF/MD/TXT chunker

Files:
- Modify: `pyproject.toml`, `.gitignore`
- Create: `projects/02-document-assistant/backend/pyproject.toml`
- Create: `projects/02-document-assistant/backend/src/document_assistant/__init__.py`
- Create: `projects/02-document-assistant/backend/src/document_assistant/config.py`
- Create: `projects/02-document-assistant/backend/src/document_assistant/models.py`
- Create: `projects/02-document-assistant/backend/src/document_assistant/chunker.py`
- Test: `projects/02-document-assistant/backend/tests/test_chunker.py`

Interfaces:
- Produces (`document_assistant.config`): `Settings`, `load_settings(repo_root: Path | None = None) -> Settings`
- Produces (`document_assistant.models`): `DocumentRecord`, `ChunkRecord`, `RetrievedChunk`, `Citation`, `AskRequest`, `AskResponse`, `ConversationSummary`, `RagEvalRequest`, `ModelInfo`
- Produces (`document_assistant.chunker`): `IngestionError(status_code: int, message: str)`, `ExtractedPage`, `RawChunk`, `extract_document_pages(filename: str, content: bytes, content_type: str | None = None) -> tuple[str, list[ExtractedPage]]`, `chunk_pages(pages: list[ExtractedPage], *, strategy: Literal["paragraph", "fixed"] = "paragraph", chunk_size: int = 800, chunk_overlap: int = 150) -> list[RawChunk]`

- [ ] **Step 1: Write failing tests in `tests/test_chunker.py`** covering PDF/MD/TXT extraction, heading preservation in `paragraph` mode, sliding window in `fixed` mode, overlap clamping, and `IngestionError` for image-only PDF, encrypted/corrupted PDF, >100 pages, >20 MB, and unsupported MIME.
- [ ] **Step 2: Run pytest and verify RED.**
- [ ] **Step 3: Register `document-assistant` in root `pyproject.toml`, add `projects/02-document-assistant/data/` to `.gitignore`, sync `uv`, and implement `config.py`, `models.py`, `chunker.py`.**
- [ ] **Step 4: Run pytest (`test_chunker.py`) and verify GREEN.**
- [ ] **Step 5: Commit.**

---

### Task 2: OpenRouter batch embedder and offline MockEmbedder

Files:
- Create: `projects/02-document-assistant/backend/src/document_assistant/embedder.py`
- Test: `projects/02-document-assistant/backend/tests/test_embedder.py`

Interfaces:
- Produces (`document_assistant.embedder`): `EMBEDDING_MODEL = "openai/text-embedding-3-small"`, `EMBEDDING_COST_PER_1M_USD = 0.02`, `EmbeddingBatchResult`, `EmbedderProtocol`, `OpenRouterEmbedder`, `MockEmbedder`, `pack_vector(vec: list[float]) -> bytes`, `unpack_vector(blob: bytes) -> list[float]`, `cosine_similarity(a: list[float], b: list[float]) -> float`

- [ ] **Step 1: Write failing tests in `tests/test_embedder.py`** covering batching >64 texts, `float32` pack/unpack roundtrip, zero-norm cosine safety, and `MockEmbedder` deterministic lexical similarity at `$0.00`.
- [ ] **Step 2: Run pytest and verify RED.**
- [ ] **Step 3: Implement `embedder.py`.**
- [ ] **Step 4: Run pytest (`test_embedder.py`) and verify GREEN.**
- [ ] **Step 5: Commit.**

---

### Task 3: SQLite document, chunk, FTS5, and conversation store

Files:
- Create: `projects/02-document-assistant/backend/src/document_assistant/store.py`
- Test: `projects/02-document-assistant/backend/tests/test_store.py`

Interfaces:
- Consumes: `document_assistant.models`, `document_assistant.embedder` (`pack_vector`, `unpack_vector`)
- Produces (`document_assistant.store`): `sanitize_fts_query(query: str) -> str`, `RagStore(db_path: Path | str)` with `init_schema()`, `add_document_with_chunks(...)`, `list_documents()`, `get_document(doc_id)`, `get_chunks_for_document(doc_id)`, `delete_document(doc_id)`, `search_fts(query: str, limit: int) -> list[tuple[ChunkRecord, float]]`, `iter_chunks_with_embeddings(embedding_model: str) -> list[tuple[ChunkRecord, list[float]]]`, `save_message(resp: AskResponse) -> None`, `list_conversations() -> list[ConversationSummary]`, `get_conversation(conversation_id: str) -> tuple[ConversationSummary, list[AskResponse]] | None`, `counts() -> tuple[int, int]`

- [ ] **Step 1: Write failing tests in `tests/test_store.py`** covering document + chunk + FTS5 roundtrip, punctuation/operator FTS5 query sanitization (`"What's the SLA for P1-critical (24/7): \"API\" *error*?"`), atomic delete removing `chunks_fts` rows, `embedding_model` filtering, and conversation/message persistence.
- [ ] **Step 2: Run pytest and verify RED.**
- [ ] **Step 3: Implement `store.py` using stdlib `sqlite3` with `chunks_fts` (`porter unicode61`).**
- [ ] **Step 4: Run pytest (`test_store.py`) and verify GREEN.**
- [ ] **Step 5: Commit.**

---

### Task 4: Hybrid retriever (BM25, vector cosine, RRF, and pre-abstention)

Files:
- Create: `projects/02-document-assistant/backend/src/document_assistant/retriever.py`
- Test: `projects/02-document-assistant/backend/tests/test_retriever.py`

Interfaces:
- Consumes: `document_assistant.store`, `document_assistant.embedder`, `document_assistant.models`
- Produces (`document_assistant.retriever`): `RRF_K = 60`, `ABSTENTION_COSINE_FLOOR = 0.25`, `RetrievalResult`, `retrieve_chunks(store: RagStore, embedder: EmbedderProtocol, query: str, *, mode: Literal["hybrid", "bm25", "vector"] = "hybrid", top_k: int = 5) -> RetrievalResult`, `should_pre_abstain(result: RetrievalResult) -> tuple[bool, str | None]`

- [ ] **Step 1: Write failing tests in `tests/test_retriever.py`** covering `bm25`, `vector`, and `hybrid` RRF fusion, mixed `embedding_model` isolation, and `should_pre_abstain` when empty or when `max_vector_score < 0.25` with zero BM25 hits.
- [ ] **Step 2: Run pytest and verify RED.**
- [ ] **Step 3: Implement `retriever.py`.**
- [ ] **Step 4: Run pytest (`test_retriever.py`) and verify GREEN.**
- [ ] **Step 5: Commit.**

---

### Task 5: Grounded RAG generator, prompt, deterministic citation verifier, and MockGenerator

Files:
- Create: `projects/02-document-assistant/backend/prompts/rag_v1.txt`
- Create: `projects/02-document-assistant/backend/src/document_assistant/generator.py`
- Test: `projects/02-document-assistant/backend/tests/test_generator.py`

Interfaces:
- Consumes: `document_assistant.models`, `document_assistant.retriever`
- Produces (`document_assistant.generator`): `SUPPORTED_CHAT_MODELS`, `GenerationError`, `verify_citations(answer: str, cited_chunk_ids: list[str], retrieved: list[RetrievedChunk]) -> tuple[list[Citation], list[str]]`, `GeneratorProtocol`, `OpenRouterGenerator`, `MockGenerator`, `answer_question(...) -> AskResponse`

- [ ] **Step 1: Write failing tests in `tests/test_generator.py`** covering valid `[1]` citation verification, hallucinated `[99]` and unknown `chunk_id` stripping/flagging, pre-abstention short-circuit (`0` LLM calls, `$0.00`), `json_schema`->`json_object` fallback, single retry on malformed JSON, and `prompt_version` path-traversal rejection.
- [ ] **Step 2: Run pytest and verify RED.**
- [ ] **Step 3: Write `prompts/rag_v1.txt` and implement `generator.py`.**
- [ ] **Step 4: Run pytest (`test_generator.py`) and verify GREEN.**
- [ ] **Step 5: Commit.**

---

### Task 6: Synthetic 6-document company corpus, 20-question golden Q&A, RAG eval suite, and CLI

Files:
- Create: `projects/02-document-assistant/dataset/generate_corpus.py`
- Create: `projects/02-document-assistant/backend/src/document_assistant/eval_suite.py`
- Create: `projects/02-document-assistant/backend/src/document_assistant/cli.py`
- Test: `projects/02-document-assistant/backend/tests/test_eval_suite.py`

Interfaces:
- Consumes: `eval_harness`, `chunker`, `embedder`, `store`, `retriever`, `generator`
- Produces: `generate_company_corpus(output_dir: Path, seed: int = 42) -> Path`, `load_golden_qa_cases(dataset_dir: Path) -> list[EvalCase]`, `score_rag_prediction(expected: dict[str, Any], predicted: dict[str, Any]) -> ScorerResult`, `run_rag_eval(settings: Settings, *, model: str, retrieval_mode: Literal["hybrid", "bm25", "vector"] = "hybrid", chunk_strategy: Literal["paragraph", "fixed"] = "paragraph", top_k: int = 5, mode: Literal["mock", "live"] = "mock", max_cost_usd: float | None = None) -> EvalRunReport`

- [ ] **Step 1: Write failing tests in `tests/test_eval_suite.py`** covering 6-doc + 20-question generation (16 answerable, 4 unanswerable), verbatim evidence grounding, answerable & unanswerable scoring, isolated ephemeral DB indexing with `eval_runs` persisted to `settings.db_path`, and `cli.py` fail-fast without API key in live mode.
- [ ] **Step 2: Run pytest and verify RED.**
- [ ] **Step 3: Implement `generate_corpus.py`, `eval_suite.py`, and `cli.py`.**
- [ ] **Step 4: Run pytest (`test_eval_suite.py`) and verify GREEN.**
- [ ] **Step 5: Commit.**

---

### Task 7: FastAPI REST endpoints and static SPA fallback

Files:
- Create: `projects/02-document-assistant/backend/src/document_assistant/api.py`
- Test: `projects/02-document-assistant/backend/tests/test_api.py`

Interfaces:
- Produces (`document_assistant.api`): `create_app(settings: Settings | None = None, embedder_override: EmbedderProtocol | None = None, generator_override: GeneratorProtocol | None = None) -> FastAPI`, `app: FastAPI`

- [ ] **Step 1: Write failing tests in `tests/test_api.py`** covering all 13 `/api/*` endpoints (health/models with no key leak, upload/list/chunks/delete, load-demo idempotency, ask + conversation history, eval run/list/detail/compare, and SPA fallback).
- [ ] **Step 2: Run pytest and verify RED.**
- [ ] **Step 3: Implement `api.py` with sync `def` handlers for blocking I/O and CORS for port `5174`.**
- [ ] **Step 4: Run pytest (`test_api.py`) and verify GREEN.**
- [ ] **Step 5: Commit.**

---

### Task 8: React + Vite + TypeScript frontend

Files:
- Create: `projects/02-document-assistant/frontend/{package.json,tsconfig.json,vite.config.ts,index.html}`
- Create: `projects/02-document-assistant/frontend/src/{main.tsx,styles.css,types.ts,api.ts,App.tsx,test-setup.ts}`
- Create: `projects/02-document-assistant/frontend/src/components/{ErrorBoundary.tsx,DocumentsView.tsx,AskView.tsx,EvalDashboardView.tsx}`
- Test: `projects/02-document-assistant/frontend/src/__tests__/App.test.tsx`

- [ ] **Step 1: Scaffold Vite React TS project, install deps via `npm.cmd install`, and write failing tests in `src/__tests__/App.test.tsx`** covering Load Demo Corpus + document upload/delete, Ask & Inspect with clickable `[1]` citation chip opening the Source Inspector and abstention badge, undefined-number safety, and Eval Dashboard retrieval-mode runner + budget-aborted badge + comparison diff.
- [ ] **Step 2: Run `npm.cmd test -- --run` and verify RED.**
- [ ] **Step 3: Implement `ErrorBoundary`, `DocumentsView`, `AskView`, `EvalDashboardView`, `App`, `api.ts`, `types.ts`, and `styles.css`.**
- [ ] **Step 4: Run `npm.cmd test -- --run` and `npm.cmd run build` and verify GREEN.**
- [ ] **Step 5: Commit.**

---

### Task 9: Generate committed corpus, run live OpenRouter retrieval benchmarks (`bm25` vs `vector` vs `hybrid`), write READMEs, and whole-branch review

- [ ] **Step 1: Generate committed 6-doc corpus and 20-question `golden_qa.json`.**
- [ ] **Step 2: Run full automated test suites (`pytest` across all workspace packages + Build 2 Vitest & Vite build).**
- [ ] **Step 3: Run live OpenRouter benchmarks comparing `bm25`, `vector`, and `hybrid` (`google/gemini-2.5-flash` + `openai/text-embedding-3-small`, `--max-cost-usd 0.25`) and `compare --latest 2`.**
- [ ] **Step 4: Write `projects/02-document-assistant/README.md` and update root `README.md` with measured `bm25` vs `vector` vs `hybrid` metrics, smoke-test FastAPI SPA serving, and commit.**
- [ ] **Step 5: Run fresh `code-reviewer` subagent (`Model: "pro"`) on `main..HEAD`, fix any Critical/Important issues in one TDD pass, and report to user.**
