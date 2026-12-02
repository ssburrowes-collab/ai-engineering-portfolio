# Build 4 Implementation Plan: Voice Receptionist

1. **Task 1**: Workspace registration (`pyproject.toml`, `.gitignore`, `uv.lock`), `backend/pyproject.toml`, `config.py`, `models.py`, `test_models_config.py`.
2. **Task 2**: `store.py` (`ReceptionistStore` with partial unique booking index), `tools.py` (6 deterministic tools + OpenAI tool schemas), `test_store_tools.py`.
3. **Task 3**: `prompts/receptionist_v1.txt`, `agent.py` (`OpenRouterReceptionist`, `MockReceptionist`, `handle_turn`), `test_agent.py`.
4. **Task 4**: `dataset/generate_scenarios.py` (12 scenarios), `eval_suite.py` (`receptionist-golden-v1`), `cli.py`, `test_eval_suite.py`.
5. **Task 5**: `api.py` (FastAPI on port `8004`, SPA fallback), `test_api.py`.
6. **Task 6**: `frontend/` (React 18 + Vite + TypeScript + Vitest on port `5176`, Web Speech STT/TTS `VoiceConsoleView`, `AppointmentsView`, `EvalDashboardView`, `ErrorBoundary`, `App.test.tsx`).
7. **Task 7**: Generate committed scenarios, full workspace pytest, live OpenRouter benchmarks (`openai/gpt-4o-mini` vs `google/gemini-2.5-flash-lite`), READMEs, SPA smoke test, whole-branch `code-reviewer` subagent review and TDD fix pass.
