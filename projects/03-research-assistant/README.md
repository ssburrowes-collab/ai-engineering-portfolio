# Research assistant (state-machine agent)

A local-first research agent built as a deterministic state machine (`plan -> search -> fetch -> synthesize -> verify`) with zero paid search API dependencies, SSRF-safe web fetching, SQLite trace persistence, FastAPI, and a React + Vite + TypeScript frontend.

## Architecture

- Planner (`planner.py`): splits a topic into 1 to 5 focused sub-questions via OpenRouter (`openai/gpt-4o-mini`, strict `json_schema` with `json_object` fallback and 1 retry). Falls back to `MockPlanner` when `OPENROUTER_API_KEY` is unset.
- Searcher and fetcher (`searcher.py`, `fetcher.py`): `web` mode queries DuckDuckGo HTML search with Wikipedia REST API fallback and fetches pages through `validate_safe_url` (blocks loopback, private, link-local, multicast, and reserved IPs; 8s timeout; 500 KB max body; strips scripts/styles). `corpus` mode searches 10 committed articles in `dataset/articles/` for deterministic demos and evals.
- Synthesizer and verifier (`synthesizer.py`): produces a structured brief (`executive_summary`, `sections`, `findings`, `evidence_gaps`, `cited_source_ids`, `insufficient_evidence`) and deterministically verifies every `[n]` marker and `source_id` against fetched sources.
- Agent state machine (`agent.py`): deduplicates URLs across sub-questions, enforces `max_subquestions`, `max_sources`, and per-job `max_cost_usd` (default $0.10), skips synthesis ($0.00) when zero sources match, and records every stage as a `TraceStep`.
- Storage (`store.py`): SQLite database (`projects/03-research-assistant/data/research.db`) storing `research_runs`, `research_sources`, `research_trace_steps`, and shared `eval_harness` runs.

## Live benchmark results

Measured on `research-golden-v1` (12 topics: 10 answerable multi-source synthesis tasks, 2 out-of-scope tasks) using `openai/gpt-4o-mini`:

| Depth | Passed | Mean score | Source recall | Citation validity | Gap detection | Fact coverage | P50 latency | Cost (USD) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `shallow` (1 query, 2 sources) | 11/12 (91.7%) | 0.917 | 1.000 | 0.917 | 0.917 | 1.000 | 4074 ms | $0.0027 |
| `deep` (3 sub-questions, 6 sources) | 12/12 (100.0%) | 0.985 | 1.000 | 1.000 | 1.000 | 0.958 | 5313 ms | $0.0038 |

Moving from `shallow` to `deep` improved mean score by `+0.069` and reached 100.0% pass rate for an additional `$0.0011` per 12-topic run.

## Run locally

From the repository root (`ai-engineering-portfolio/`):

```powershell
# Start FastAPI (serves API + built frontend/dist on port 8003)
$env:PYTHONPATH=".venv\Lib\site-packages;packages\eval_harness\src;projects\03-research-assistant\backend\src"
python -m uvicorn research_assistant.api:app --host 127.0.0.1 --port 8003
```

For frontend development with hot reload (port `5175`, proxying `/api` to `127.0.0.1:8003`):

```powershell
cd projects/03-research-assistant/frontend
npm.cmd run dev
```

## Run evaluations

```powershell
$env:PYTHONPATH=".venv\Lib\site-packages;packages\eval_harness\src;projects\03-research-assistant\backend\src"
python -m research_assistant.cli eval --mode live --depth deep --model openai/gpt-4o-mini --max-cost-usd 0.25
python -m research_assistant.cli compare --latest 2
```
