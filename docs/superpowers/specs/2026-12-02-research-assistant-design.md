# Build 3 Design Spec: Research Assistant (Approach A)

## Overview

`projects/03-research-assistant/` is a local-first agentic research assistant built as a deterministic state machine (`plan -> search -> fetch -> synthesize -> verify`) with zero paid search API dependencies, SSRF-safe web fetching, offline corpus evaluation, SQLite trace persistence, FastAPI backend (port `8003`), and React + Vite + TypeScript frontend (port `5175`).

## Core pipeline

1. **Planner (`planner.py`)**: breaks a user topic into `max_subquestions` (1 to 5, default 3) focused sub-questions via OpenRouter (`openai/gpt-4o-mini`, strict `json_schema` with `json_object` fallback and 1 retry). Offline fallback: `MockPlanner`.
2. **Searcher & Fetcher (`searcher.py`, `fetcher.py`)**:
   - `web` mode: DuckDuckGo HTML search with Wikipedia REST API fallback.
   - `corpus` mode: deterministic keyword search over 10 committed research articles in `dataset/articles/`.
   - SSRF safety: `validate_safe_url` allows only `http`/`https`, resolves hostnames via `socket.getaddrinfo`, and blocks loopback, private, link-local, multicast, and reserved IPs. Response body capped at 500 KB, timeout 8s, HTML cleaned to text, stored excerpt capped at 4,000 chars.
3. **Synthesizer & Verifier (`synthesizer.py`)**: synthesizes a structured report (`executive_summary`, `sections` with inline `[n]` citations, `findings`, `evidence_gaps`, `cited_source_ids`, `insufficient_evidence`). `verify_report_citations` deterministically resolves `[n]` and `source_id`s against fetched sources and flags any `unverified_citations`.
4. **Agent State Machine (`agent.py`)**: executes `plan -> search -> fetch -> synthesize -> verify`, deduplicates URLs across sub-questions, enforces `max_subquestions`, `max_sources` (1 to 10), and `max_cost_usd` (default `$0.10`), skips synthesis (`$0.00`) when zero sources match, and logs every stage as a `TraceStep`.
5. **Storage (`store.py`)**: SQLite (`projects/03-research-assistant/data/research.db`) storing `research_runs`, `sources`, `trace_steps`, plus shared `eval_harness` tables.

## Evaluation suite (`research-golden-v1`)

- 10 curated multi-topic research articles + 12 golden research tasks (10 answerable multi-source topics, 2 out-of-scope topics expecting `insufficient_evidence=True`).
- Answerable score: `0.30 * source_recall + 0.25 * citation_validity + 0.35 * fact_coverage + 0.10 * structure_score`; `passed = score >= 0.75 and citation_validity == 1.0 and not insufficient_evidence`.
- Out-of-scope score: `1.0` if `insufficient_evidence and not unverified_citations` else `0.0`.
- Live benchmark: `shallow` (`max_subquestions=1, max_sources=2`) vs `deep` (`max_subquestions=3, max_sources=6`) on `openai/gpt-4o-mini` with `--max-cost-usd 0.25` each.
