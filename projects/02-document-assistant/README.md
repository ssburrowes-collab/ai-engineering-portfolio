# Document assistant (Hybrid RAG)

A local-first document question-answering system built with SQLite FTS5 BM25, OpenRouter embeddings (`openai/text-embedding-3-small`), Reciprocal Rank Fusion (RRF), FastAPI, and a React + Vite + TypeScript frontend.

## Architecture

- Ingestion (`chunker.py`): extracts text from PDF (via PyMuPDF), Markdown, and TXT files with size/page limits and supports `paragraph` (heading-aware) and `fixed` chunking strategies.
- Storage (`store.py`): SQLite database storing `documents`, `chunks` (with `float32` BLOB embeddings), `chunks_fts` (FTS5 virtual table), `conversations`, and `messages`.
- Retrieval (`retriever.py`): supports `bm25`, `vector` (cosine similarity filtered by `embedding_model`), and `hybrid` (Reciprocal Rank Fusion with `k=60`), plus a pre-abstention cosine floor (`0.25`).
- Generation (`generator.py`): calls OpenRouter with strict `json_schema` output (falling back to `json_object` with 1 retry), verifies inline `[n]` citations against retrieved chunks, and flags hallucinated citations. Falls back to `MockEmbedder` and `MockGenerator` when `OPENROUTER_API_KEY` is unset.
- Evaluation (`eval_suite.py`, `cli.py`): indexes the 6-document company corpus into an isolated ephemeral SQLite DB, runs the 20-question golden QA suite (16 answerable, 4 unanswerable), and saves run summaries to `EvalStore`.

## Live benchmark results

Measured on `rag-golden-v1` (20 questions: 16 answerable, 4 unanswerable) using `openai/gpt-4o-mini` (default model, since `google/gemini-2.5-flash` was retired on OpenRouter) and `openai/text-embedding-3-small` with `paragraph` chunking and `top_k=5`:

| Retrieval mode | Passed | Mean score | Recall@5 | MRR | Citation validity | Abstention accuracy | Answer coverage | P50 latency | Cost (USD) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `bm25` | 20/20 (100.0%) | 0.981 | 1.000 | 1.000 | 1.000 | 1.000 | 0.925 | 1532 ms | $0.0040 |
| `vector` | 20/20 (100.0%) | 0.988 | 1.000 | 1.000 | 1.000 | 1.000 | 0.950 | 1370 ms | $0.0041 |
| `hybrid` | 20/20 (100.0%) | 0.981 | 1.000 | 1.000 | 1.000 | 1.000 | 0.925 | 1534 ms | $0.0042 |

## Run locally

From the repository root (`ai-engineering-portfolio/`):

```powershell
# Start FastAPI (serves API + built frontend/dist on port 8002)
$env:PYTHONPATH=".venv\Lib\site-packages;packages\eval_harness\src;projects\02-document-assistant\backend\src"
python -m uvicorn document_assistant.api:app --host 127.0.0.1 --port 8002
```

For frontend development with hot reload (port `5174`, proxying `/api` to `127.0.0.1:8002`):

```powershell
cd projects/02-document-assistant/frontend
npm.cmd run dev
```

## Run evaluations

```powershell
$env:PYTHONPATH=".venv\Lib\site-packages;packages\eval_harness\src;projects\02-document-assistant\backend\src"
python -m document_assistant.cli eval --mode live --retrieval-mode hybrid --model openai/gpt-4o-mini --max-cost-usd 0.25
python -m document_assistant.cli compare --latest 2
```
