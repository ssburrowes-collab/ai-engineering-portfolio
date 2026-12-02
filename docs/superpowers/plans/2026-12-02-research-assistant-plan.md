# Build 3 Implementation Plan: Research Assistant

1. **Task 1**: Workspace registration (`pyproject.toml`, `.gitignore`), `backend/pyproject.toml`, `config.py`, `models.py`, `test_models_config.py`.
2. **Task 2**: `searcher.py` (`CorpusSearcher`, `WebSearcher`), `fetcher.py` (`validate_safe_url`, `html_to_text`, `fetch_url`), `test_search_fetch.py`.
3. **Task 3**: `prompts/plan_v1.txt`, `prompts/synth_v1.txt`, `planner.py`, `synthesizer.py` (`verify_report_citations`), `test_planner_synthesizer.py`.
4. **Task 4**: `store.py` (`ResearchStore`), `agent.py` (`run_research`), `test_agent_store.py`.
5. **Task 5**: `dataset/generate_corpus.py`, `eval_suite.py` (`research-golden-v1`), `cli.py`, `test_eval_suite.py`.
6. **Task 6**: `api.py` (FastAPI on port `8003`, SPA fallback), `test_api.py`.
7. **Task 7**: `frontend/` (React 18 + Vite + TypeScript + Vitest on port `5175`, `ResearchStudioView`, `HistoryView`, `EvalDashboardView`, `ErrorBoundary`, `App.test.tsx`).
8. **Task 8**: Generate committed corpus, full workspace pytest, live OpenRouter benchmarks (`shallow` vs `deep` on `openai/gpt-4o-mini`), READMEs, SPA smoke test, whole-branch `code-reviewer` subagent review and fix pass.
