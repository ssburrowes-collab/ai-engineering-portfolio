# Build 5 Design Spec: Evaluation Platform

## Overview

`projects/05-eval-platform/` is a unified LLM evaluation, prompt A/B testing, and CI/CD regression gate platform built on top of `packages/eval_harness/`. It aggregates historical `EvalStore` runs across all 4 portfolio projects (`01-invoice-processor`, `02-document-assistant`, `03-research-assistant`, `04-voice-receptionist`), runs custom prompt/model A/B experiments (`prompt-ab-golden-v1`) with deterministic + LLM-as-a-Judge graders, and enforces configurable CI/CD regression gates.

## Core components

1. **Multi-Project Registry (`registry.py`)**: discovers SQLite `EvalStore` databases for Builds 1 to 4 plus `projects/05-eval-platform/data/eval_platform.db`, listing suites, latest summaries, and per-case results from one API.
2. **Pluggable Graders (`graders.py`)**:
   - `grade_contains_terms`: deterministic case-insensitive coverage of required terms.
   - `grade_json_schema`: deterministic JSON parsing and required-key validation.
   - `OpenRouterJudge` / `MockJudge`: LLM-as-a-Judge rubric grader returning strict JSON `{score, rationale}` (`0.0` to `1.0`) with offline mock fallback.
3. **Regression Gate Engine (`gates.py`)**: evaluates baseline vs candidate `EvalRunReport` against `GatePolicy` (`min_pass_rate`, `max_score_drop`, `max_p50_latency_increase_ms`, `max_cost_usd`), returning `passed: bool`, structured `checks`, per-case `regressions`, and a Markdown summary. CLI `gate` exits `0` on PASS and `2` on FAIL.
4. **Prompt A/B Lab (`experiments.py`, `dataset/generate_dataset.py`)**: 10-case `prompt-ab-golden-v1` dataset comparing `v1_naive` vs `v2_structured` on `openai/gpt-4o-mini` (`--max-cost-usd 0.25` each).
5. **FastAPI (port `8005`) & React/Vite Frontend (port `5177`)**: Portfolio Overview, Compare & Regression Gate, and Prompt A/B Lab views.
