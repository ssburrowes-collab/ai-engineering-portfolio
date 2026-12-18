# AI Engineering Portfolio

Full-stack AI applications backed by a shared evaluation harness, deterministic validation rules, and reproducible benchmark suites.

## Repository layout

- `packages/eval_harness/`: Reusable Python evaluation package (`eval_harness`) providing generic `EvalCase` / `EvalRunReport` contracts, p50 and p95 latency tracking, token and USD cost accounting, per-run `max_cost_usd` budget caps, SQLite run persistence, and baseline vs candidate diff reports.
- `projects/01-invoice-processor/`: Build 1. Full-stack AI invoice processor (FastAPI, Pydantic v2, `pymupdf`, `Pillow`, OpenRouter multimodal models, SQLite, React + Vite + TypeScript) with deterministic math, tax-rate, and date checks, split-pane human review queue, and a 17-case synthetic golden evaluation dataset.
- `projects/02-document-assistant/`: Build 2. Local-first Hybrid RAG document assistant (SQLite FTS5 BM25 + OpenRouter `openai/text-embedding-3-small` vectors + Reciprocal Rank Fusion, FastAPI, React + Vite + TypeScript) with grounded citation verification, abstention gating, and a 20-question golden QA evaluation suite.
- `projects/03-research-assistant/`: Build 3. Deterministic state-machine research assistant (`plan -> search -> fetch -> synthesize -> verify`, DuckDuckGo/Wikipedia + offline corpus, SSRF-safe fetcher, SQLite traces, FastAPI, React + Vite + TypeScript) with citation verification, budget caps, and a 12-topic golden research evaluation suite.
- `projects/04-voice-receptionist/`: Build 4. Local-first voice receptionist (Microsoft Neural TTS via `edge-tts`, browser Web Speech API STT + text fallback, FastAPI function calling, SQLite calendar with double-booking prevention, human escalation tickets, React + Vite + TypeScript) with a 12-scenario multi-turn evaluation suite.
- `projects/05-eval-platform/`: Build 5. Unified LLM evaluation and regression gate platform aggregating Builds 1 through 5 `EvalStore` databases, deterministic + LLM-as-Judge graders, CLI regression gate (exit code `0`/`2`), Prompt A/B Lab (`v1_naive` vs `v2_structured`), FastAPI on port `8005`, and React + Vite + TypeScript UI.

## Projects

| Project | Stack | Status | Benchmark summary |
| --- | --- | --- | --- |
| [01-invoice-processor](projects/01-invoice-processor/README.md) | Python, FastAPI, OpenRouter, SQLite, React, TypeScript | Complete | `google/gemini-2.5-flash`: 17/17 passed, 0.9954 mean score, 100.0% routing accuracy, $0.01503 per 17-invoice run |
| [02-document-assistant](projects/02-document-assistant/README.md) | Python, FastAPI, SQLite FTS5, OpenRouter, React, TypeScript | Complete | `openai/gpt-4o-mini` (`rag-golden-v1`, 20 QA): 20/20 passed (100.0%), Recall@5 1.000, MRR 1.000, Citation validity 1.000, Abstention 1.000, mean score 0.981-0.988 across `bm25`/`vector`/`hybrid`, $0.0040-$0.0042 per run |
| [03-research-assistant](projects/03-research-assistant/README.md) | Python, FastAPI, SQLite, OpenRouter, React, TypeScript | Complete | `openai/gpt-4o-mini` (`research-golden-v1`, 12 topics): `deep` 12/12 passed (100.0%, 0.985 mean score, $0.0038) vs `shallow` 11/12 (91.7%, 0.917 mean score, $0.0027) |
| [04-voice-receptionist](projects/04-voice-receptionist/README.md) | Python, FastAPI, SQLite, OpenRouter, Web Speech API, React, TypeScript | Complete | `receptionist-golden-v1` (12 scenarios): `openai/gpt-4o-mini` 12/12 passed (100.0%, 0.983 mean score, 2572 ms, $0.0037) vs `google/gemini-2.5-flash-lite` 7/12 (0.588, 1166 ms, $0.0016) |
| [05-eval-platform](projects/05-eval-platform/README.md) | Python, FastAPI, SQLite, OpenRouter, React, TypeScript | Complete | `prompt-ab-golden-v1` (10 cases, `openai/gpt-4o-mini`): `v2_structured` 10/10 passed (100.0%, 1.000 mean score, 1260 ms, $0.0006) vs `v1_naive` 0/10 (0.170, 1974 ms, $0.0004); regression gate PASS |

## Narrated video demos

Short 1080p narrated walkthroughs built with HyperFrames showing each live application, pipeline architecture, and measured evaluation benchmarks:

| Build | Demo video | Duration |
| --- | --- | --- |
| Build 1: AI Invoice Processor | [01-invoice-processor.mp4](docs/demos/renders/01-invoice-processor.mp4) | 50s |
| Build 2: Hybrid RAG Document Assistant | [02-document-assistant.mp4](docs/demos/renders/02-document-assistant.mp4) | 54s |
| Build 3: State-Machine Research Assistant | [03-research-assistant.mp4](docs/demos/renders/03-research-assistant.mp4) | 47s |
| Build 4: AI Voice Receptionist | [04-voice-receptionist.mp4](docs/demos/renders/04-voice-receptionist.mp4) | 50s |
| Build 5: LLM Evaluation & Regression Gate Platform | [05-eval-platform.mp4](docs/demos/renders/05-eval-platform.mp4) | 49s |

## Quick start (Project 1)

1. Copy `.env.example` to `.env` and set `OPENROUTER_API_KEY`.
2. Sync Python workspace dependencies and build the frontend:

```powershell
uv sync
cd projects/01-invoice-processor/frontend
npm.cmd install
npm.cmd run build
```

3. Run all automated tests (offline, $0.00 cost):

```powershell
# From repo root
uv run pytest -v

# Frontend tests
cd projects/01-invoice-processor/frontend
npm.cmd test -- --run
```

4. Start the full-stack app (FastAPI serves both `/api/*` and the built React app):

```powershell
uv run uvicorn invoice_processor.api:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` in your browser.
