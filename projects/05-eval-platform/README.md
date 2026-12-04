# Evaluation & Regression Gate Platform (Build 5)

Unified evaluation, prompt A/B experimentation, and CI regression gate platform covering all five builds in this portfolio.

## What it does

- Aggregates SQLite `EvalStore` databases from Builds 1 through 5 into a single portfolio scorecard.
- Evaluates baseline vs candidate runs against a configurable `GatePolicy` (`min_pass_rate`, `max_score_drop`, `max_p50_latency_increase_ms`, `max_cost_usd`) and exits with code `0` on pass or `2` on fail for CI pipelines.
- Runs a 10-case `prompt-ab-golden-v1` support triage benchmark comparing `v1_naive` against `v2_structured` using deterministic JSON schema, routing, and term-coverage graders plus an optional LLM-as-Judge rubric.
- Enforces per-run `max_cost_usd` budget caps and surfaces `Budget Cap Reached` warnings in the CLI and React UI.

## Architecture

- `backend/src/eval_platform/registry.py`: Read-only aggregator over Builds 1 through 5 `EvalStore` SQLite files.
- `backend/src/eval_platform/graders.py`: Deterministic `grade_contains_terms` and `grade_json_schema` graders, plus `OpenRouterJudge` and `MockJudge` rubric scorers.
- `backend/src/eval_platform/gates.py`: `evaluate_regression_gate` comparing baseline and candidate runs and generating a Markdown CI report.
- `backend/src/eval_platform/experiments.py`: `run_prompt_ab_eval` executing `prompt-ab-golden-v1` in `mock` or `live` mode.
- `backend/src/eval_platform/cli.py`: CLI commands `eval`, `compare`, and `gate`.
- `backend/src/eval_platform/api.py`: FastAPI service on port `8005` serving `/api/*` and the built React SPA.
- `frontend/`: React 18 + Vite + TypeScript UI (dev port `5177`, proxy `/api` to `127.0.0.1:8005`) with Portfolio Overview, Compare & Gate, and Prompt A/B Lab views.

## Live benchmark (`prompt-ab-golden-v1`, `openai/gpt-4o-mini`)

| Prompt version | Run ID | Passed | Mean score | Schema validity | Routing accuracy | p50 latency | Cost (USD) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `v1_naive` | `d256f1248e70` | 0/10 (0.0%) | 0.170 | 0.000 | 0.000 | 1974 ms | $0.0004 |
| `v2_structured` | `9690c1210796` | 10/10 (100.0%) | 1.000 | 1.000 | 1.000 | 1260 ms | $0.0006 |

Regression gate (`v1_naive` -> `v2_structured`): PASS (`score_delta=+0.830`, `p50_delta=-714 ms`, `cost_delta=+$0.0002`, 10/10 cases improved).

## Local run

1. Ensure `OPENROUTER_API_KEY` is set in the repository root `.env` (optional for `mock` mode).
2. Build the frontend once:

```powershell
cd projects/05-eval-platform/frontend
npm.cmd install
npm.cmd run build
```

3. Start the FastAPI server from the repository root:

```powershell
$env:PYTHONPATH=".venv\Lib\site-packages;packages\eval_harness\src;projects\05-eval-platform\backend\src"
python -m uvicorn eval_platform.api:app --host 127.0.0.1 --port 8005
```

Open `http://127.0.0.1:8005` in your browser.

## CLI commands

```powershell
# Run offline deterministic A/B eval
python -m eval_platform.cli eval --mode mock --prompt-version v2_structured

# Run live OpenRouter A/B eval with cost cap
python -m eval_platform.cli eval --mode live --prompt-version v2_structured --model openai/gpt-4o-mini --max-cost-usd 0.25

# Compare latest two runs for a project
python -m eval_platform.cli compare --project 05-eval-platform

# Run CI regression gate (exit 0 on PASS, exit 2 on FAIL)
python -m eval_platform.cli gate --project 05-eval-platform --min-pass-rate 0.80 --max-score-drop 0.05
```
