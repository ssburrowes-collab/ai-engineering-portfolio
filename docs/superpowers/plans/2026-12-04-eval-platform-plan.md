# Build 5 Implementation Plan: Evaluation Platform

1. **Task 1**: Workspace registration (`pyproject.toml`, `.gitignore`, `uv.lock`), `backend/pyproject.toml`, `config.py`, `models.py`, `test_models_config.py`.
2. **Task 2**: `graders.py` (`grade_contains_terms`, `grade_json_schema`, `OpenRouterJudge`, `MockJudge`), `gates.py` (`GatePolicy`, `evaluate_regression_gate`), `test_graders_gates.py`.
3. **Task 3**: `registry.py`, `prompts/v1_naive.txt`, `prompts/v2_structured.txt`, `dataset/generate_dataset.py`, `experiments.py`, `cli.py`, `test_registry_experiments.py`.
4. **Task 4**: `api.py` (FastAPI on port `8005`, SPA fallback), `test_api.py`.
5. **Task 5**: `frontend/` (React 18 + Vite + TypeScript + Vitest on port `5177`, `PortfolioOverviewView`, `CompareGateView`, `ExperimentLabView`, `ErrorBoundary`, `App.test.tsx`).
6. **Task 6**: Generate committed dataset, full workspace pytest, live OpenRouter Prompt A/B benchmark (`v1_naive` vs `v2_structured`), READMEs, SPA smoke test, whole-branch `code-reviewer` subagent review and TDD fix pass.
