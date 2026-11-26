# Build 1: AI invoice processor and shared evaluation harness design

Date: 2026-11-26
Status: Proposed for review

## Intent and the why

This document specifies the initial structure of `ai-engineering-portfolio/` and its first application: a full-stack AI invoice processor paired with a reusable Python evaluation harness.

Most AI demos stop at a single prompt call and return raw JSON. Production document pipelines need three layers working together: multimodal extraction into a strict schema, deterministic validation rules that catch math and date errors independent of the model, and a human review queue for flagged records. Pairing this application with an evaluation harness from day one produces concrete accuracy, latency, and token-cost benchmarks across models and prompt versions.

Building the evaluation harness as a shared monorepo package (`packages/eval_harness/`) lets later projects in this portfolio (Document RAG Assistant, Research Assistant, Voice Receptionist) reuse the same runner, cost accounting, SQLite run history, and run-comparison diffs without rewriting infrastructure.

## Goals, non-goals, and anti-goals

### Goals

- Ingest PDFs (1 to 5 pages) and images (PNG, JPG, JPEG, WEBP) up to 10 MB per file.
- Extract structured invoice fields via OpenRouter multimodal models (`google/gemini-2.5-flash` as default, plus `openai/gpt-4o-mini` and `google/gemini-2.5-flash-lite` selectable for benchmarking): `vendor_name`, `invoice_number`, `invoice_date`, `due_date`, `currency`, `line_items` (`description`, `quantity`, `unit_price`, `amount`), `subtotal`, `tax`, `total`, and per-field confidence scores (`0.0` to `1.0`).
- Run deterministic post-extraction validation independent of the LLM:
  - Required fields present (`vendor_name`, `invoice_number`, `invoice_date`, `total`).
  - Line-item math: when `quantity` and `unit_price` are present, `abs(round(quantity * unit_price, 2) - amount) <= 0.02`.
  - Subtotal math: when `line_items` is non-empty and `subtotal` is present, `abs(sum(item.amount) - subtotal) <= 0.02`.
  - Total math: when `subtotal` is present, `abs(subtotal + (tax or 0) - total) <= 0.02`.
  - Date validity: valid ISO `YYYY-MM-DD` date strings, and `due_date >= invoice_date` when both are present.
  - Confidence threshold: any required field or monetary total (`subtotal`, `tax`, `total`) with confidence `< 0.85` raises a low-confidence flag.
- Route invoices automatically after extraction: `auto_approved` when there are zero validation errors and zero low-confidence flags; otherwise `needs_review`.
- Provide a Human Review Queue UI with status filters (`needs_review`, `auto_approved`, `approved`, `rejected`), a split-pane view showing rendered invoice page images (page switcher and zoom) beside editable extracted fields and line items, inline error and low-confidence banners, live deterministic re-validation, Approve and Reject actions with an optional reviewer note, and a persistent audit trail (`review_events`) keeping both the original extracted JSON and the human-corrected JSON.
- Build `packages/eval_harness/` with domain-agnostic contracts (`EvalCase`, `EvalResult`, `Scorer`, `EvalSuite`, `EvalRunReport`), latency percentiles (`p50`, `p95` in milliseconds), token and USD cost tracking, SQLite run storage, and JSON plus Markdown comparison reports.
- Generate a deterministic synthetic golden dataset of 16 realistic invoices covering clean single-page PDFs, a 2-page PDF, tilted or noisy PNG/JPG scans, a zero-tax invoice, a non-USD currency invoice, a missing optional due date, and intentional math-mismatch or unreadable-field cases that must route to `needs_review`.
- Keep all automated `pytest` suites completely free using mocked LLM responses, while supporting explicit opt-in live OpenRouter evaluation runs (`mode="live"` or `--live`) guarded by a configurable `max_cost_usd` budget cap (default `$0.25`) that stops further API calls if exceeded.

### Non-goals

- Authentication, role-based access control, or multi-tenancy.
- External ERP connectors (Dynamics 365, QuickBooks, Xero) or email inbox ingestion.
- Cloud deployment manifests, Terraform, or Docker production orchestration.
- Custom model fine-tuning or training local OCR weights.

### Anti-goals

- Shipping a thin LLM prompt wrapper without deterministic math checks or benchmark metrics.
- Coupling `packages/eval_harness/` types or database tables to invoice-specific field names.
- Calling paid OpenRouter endpoints inside `pytest` or CI checks.
- Requiring external OS binaries on Windows such as Poppler or Tesseract.

## Constraints

- Host environment: Windows 11 with `uv` (0.12.x), Python 3.14 installed on host, Node 24 (`npm.cmd` and `npx.cmd` required in PowerShell due to script execution policy), and Git. Python packages must specify `requires-python = ">=3.12"` so `uv` can resolve Python 3.12 or 3.13 if any dependency wheel (such as `pymupdf`) is not yet published for 3.14.
- Zero OS binary dependencies: PDF rendering uses `pymupdf` (`fitz`) and `Pillow`; synthetic invoice generation uses `reportlab` and `Pillow`; persistence uses Python stdlib `sqlite3`.
- API provider and budget: OpenRouter (`https://openrouter.ai/api/v1`) called via the official `openai` Python SDK. Current account budget is `$1.44`. `.env` is gitignored and never exposed to the browser or printed in logs.
- Document normalization: PDFs are rendered to PNG at 150 DPI, capped at 5 pages (uploads over 5 pages or over 10 MB return HTTP 400 or 413 with a descriptive JSON error), and each page image's longest edge is capped at 1600 px PNG to bound vision token usage.

## Approaches considered

Three architecture options were evaluated before selecting Approach A:

1. Approach A (Selected): Shared Python evaluation package (`packages/eval_harness/`) + FastAPI backend + React/Vite/TypeScript frontend + SQLite. This matches production AI engineering stacks, gives a responsive split-pane document viewer and inline field editor for the review queue, and keeps the Python core clean and reusable across future portfolio projects. It requires two local dev processes during development (FastAPI and Vite), while production mode serves the built `dist/` bundle directly from FastAPI.
2. Approach B: Shared Python evaluation package + FastAPI + Jinja2/HTMX + SQLite. Single Python process and no Node build step, at the cost of clunkier split-pane PDF/image zoom and dynamic line-item table editing.
3. Approach C: Shared Python evaluation package + Streamlit + SQLite. Fastest to prototype, but constrained layout control makes side-by-side review queues look like internal scripts rather than production web software.

## Architecture and contracts

### Monorepo layout

```text
ai-engineering-portfolio/
├── .env                          # Gitignored OpenRouter key and local config
├── .env.example                  # Safe template committed to git
├── .gitignore
├── pyproject.toml                # uv workspace root
├── docs/
│   └── superpowers/
│       └── specs/
│           └── 2026-11-26-invoice-processor-design.md
├── packages/
│   └── eval_harness/
│       ├── pyproject.toml
│       ├── src/
│       │   └── eval_harness/
│       │       ├── __init__.py
│       │       ├── types.py      # EvalCase, EvalResult, EvalRunReport, CostBreakdown
│       │       ├── runner.py     # Async/sync suite runner with max_cost_usd guard
│       │       ├── metrics.py    # Latency p50/p95, token/USD totals, aggregation
│       │       ├── store.py      # SQLite persistence for eval runs and case results
│       │       └── compare.py    # Baseline vs candidate diff (JSON + Markdown)
│       └── tests/
└── projects/
    └── 01-invoice-processor/
        ├── README.md
        ├── data/                 # Gitignored runtime uploads and invoices.db
        ├── dataset/
        │   ├── generate_dataset.py
        │   ├── manifest.json
        │   ├── files/            # 16 generated PDF/PNG/JPG invoices
        │   └── labels/           # 16 ground-truth JSON files
        ├── backend/
        │   ├── pyproject.toml
        │   ├── prompts/
        │   │   └── v1.txt
        │   ├── src/
        │   │   └── invoice_processor/
        │   │       ├── __init__.py
        │       ├── config.py
        │       ├── models.py     # Pydantic v2 domain and API schemas
        │       ├── ingest.py     # File validation, PDF/image -> normalized PNGs
        │       ├── extractor.py  # OpenRouter client + mock extractor + pricing
        │       ├── validator.py  # Deterministic math, date, and confidence checks
        │       ├── db.py         # SQLite repository for invoices and review_events
        │       ├── eval_suite.py # Invoice scorer + dataset loader for eval_harness
        │       └── api.py        # FastAPI routes and static dist/ serving
        │   └── tests/
        └── frontend/
            ├── package.json
            ├── vite.config.ts
            └── src/
                ├── api.ts
                ├── types.ts
                ├── App.tsx
                └── components/
```

### Data models

Core Pydantic v2 models in `projects/01-invoice-processor/backend/src/invoice_processor/models.py`:

- `LineItem`: `description: str`, `quantity: float | None`, `unit_price: float | None`, `amount: float`
- `InvoiceData`: `vendor_name: str | None`, `invoice_number: str | None`, `invoice_date: str | None` (`YYYY-MM-DD`), `due_date: str | None` (`YYYY-MM-DD`), `currency: str | None` (3-letter ISO 4217 code), `line_items: list[LineItem]`, `subtotal: float | None`, `tax: float | None`, `total: float | None`
- `FieldConfidences`: `vendor_name: float`, `invoice_number: float`, `invoice_date: float`, `due_date: float`, `currency: float`, `subtotal: float`, `tax: float`, `total: float`, `line_items: float` (each constrained to `0.0 <= x <= 1.0`)
- `ValidationIssue`: `code: str`, `field: str`, `severity: Literal["error", "warning"]`, `message: str`
- `ExtractionResult`: `data: InvoiceData`, `confidences: FieldConfidences`, `issues: list[ValidationIssue]`, `status: Literal["auto_approved", "needs_review"]`, `model: str`, `prompt_version: str`, `latency_ms: int`, `prompt_tokens: int`, `completion_tokens: int`, `cost_usd: float`
- `ReviewEvent`: `id: str`, `invoice_id: str`, `action: Literal["approved", "rejected", "edited"]`, `note: str | None`, `before_data: InvoiceData`, `after_data: InvoiceData`, `created_at: str`
- `InvoiceRecord`: `id: str`, `filename: str`, `mime_type: str`, `page_count: int`, `status: Literal["auto_approved", "needs_review", "approved", "rejected"]`, `extracted_data: InvoiceData`, `current_data: InvoiceData`, `confidences: FieldConfidences`, `issues: list[ValidationIssue]`, `model: str`, `prompt_version: str`, `latency_ms: int`, `prompt_tokens: int`, `completion_tokens: int`, `cost_usd: float`, `created_at: str`, `updated_at: str`, `review_events: list[ReviewEvent]`

Core types in `packages/eval_harness/src/eval_harness/types.py`:

- `EvalCase`: `case_id: str`, `input_ref: str`, `expected: dict[str, Any]`, `tags: list[str]`
- `EvalCaseResult`: `case_id: str`, `passed: bool`, `score: float`, `field_scores: dict[str, float]`, `predicted: dict[str, Any]`, `expected: dict[str, Any]`, `latency_ms: int`, `prompt_tokens: int`, `completion_tokens: int`, `cost_usd: float`, `error: str | None`, `tags: list[str]`
- `EvalRunSummary`: `run_id: str`, `suite_name: str`, `model: str`, `prompt_version: str`, `mode: Literal["mock", "live"]`, `case_count: int`, `passed_count: int`, `mean_score: float`, `p50_latency_ms: int`, `p95_latency_ms: int`, `total_prompt_tokens: int`, `total_completion_tokens: int`, `total_cost_usd: float`, `aborted_by_budget: bool`, `created_at: str`, `extra_metrics: dict[str, float]`
- `EvalRunReport`: `summary: EvalRunSummary`, `results: list[EvalCaseResult]`
- `EvalComparison`: `baseline: EvalRunSummary`, `candidate: EvalRunSummary`, `score_delta: float`, `latency_p50_delta_ms: int`, `cost_delta_usd: float`, `case_diffs: list[dict[str, Any]]`, `markdown_report: str`

### OpenRouter extraction contract

- Client uses `openai.OpenAI(base_url="https://openrouter.ai/api/v1", api_key=settings.openrouter_api_key)`.
- Prompts live in versioned text files under `projects/01-invoice-processor/backend/prompts/` (starting with `v1.txt`).
- All rendered page PNGs for an invoice are passed in a single user message as `image_url` entries (`data:image/png;base64,...`) alongside the extraction instruction.
- Structured output uses OpenRouter `response_format={"type": "json_schema", "json_schema": ...}` with `strict: True` where supported, plus a single corrective retry if the model returns malformed JSON or fails Pydantic validation.
- Supported models exposed via `/api/models`:
  - `google/gemini-2.5-flash` (default)
  - `openai/gpt-4o-mini`
  - `google/gemini-2.5-flash-lite`
- Cost calculation checks `usage.cost` (or OpenRouter response metadata) first and falls back to a local per-1M token pricing table for the configured models so `cost_usd` is always populated.

### Deterministic validation rules

`validator.py` runs purely in Python on `(InvoiceData, FieldConfidences)` and returns `(list[ValidationIssue], recommended_status)`:

1. `REQUIRED_FIELD_MISSING` (`error`): raised when `vendor_name`, `invoice_number`, `invoice_date`, or `total` is `None` or empty string after trimming.
2. `INVALID_DATE_FORMAT` (`error`): raised when `invoice_date` or non-null `due_date` cannot be parsed as `YYYY-MM-DD`.
3. `DUE_BEFORE_INVOICE_DATE` (`error`): raised when both dates parse cleanly and `due_date < invoice_date`.
4. `LINE_ITEM_MATH_MISMATCH` (`error`, field `line_items[i]`): raised when `quantity` and `unit_price` are both non-null and `abs(round(quantity * unit_price, 2) - amount) > 0.02`.
5. `SUBTOTAL_MATH_MISMATCH` (`error`, field `subtotal`): raised when `line_items` is non-empty, `subtotal` is non-null, and `abs(sum(item.amount for item in line_items) - subtotal) > 0.02`.
6. `TOTAL_MATH_MISMATCH` (`error`, field `total`): raised when `subtotal` and `total` are non-null and `abs(subtotal + (tax or 0.0) - total) > 0.02`.
7. `LOW_CONFIDENCE` (`warning` severity): raised on any field in `{vendor_name, invoice_number, invoice_date, subtotal, tax, total}` whose value is non-null (or required) and confidence `< 0.85`. Also raised on `line_items` when `confidences.line_items < 0.85`.

Routing rule: `status = "auto_approved"` if and only if `issues` is empty; any issue (`error` or `warning` low-confidence flag) routes to `"needs_review"`.

Human edit confidence rule: during `/validate` and `/review`, any field in `InvoiceData` whose value changed compared to `extracted_data` (or whose `line_items` changed compared to `extracted_data.line_items`) is treated as human-verified (`confidence = 1.0`) for validation and persisted back into `confidences_json`. When `action == "approved"`, all fields are marked human-verified (`1.0`).

Review approval rule (pending user confirmation between strict block vs override-with-note): proposed behavior blocks `action == "approved"` with HTTP 422 when any `error`-severity issue remains on the submitted data, requiring the reviewer to either fix the field values or choose `action == "rejected"`. `warning`-severity `LOW_CONFIDENCE` flags do not block `approved`.

### SQLite schema

All tables live in `INVOICE_DB_PATH` (default `projects/01-invoice-processor/data/invoices.db`), initialized cleanly on app startup and test setup:

- `invoices`: `id TEXT PRIMARY KEY`, `filename TEXT NOT NULL`, `mime_type TEXT NOT NULL`, `page_count INTEGER NOT NULL`, `status TEXT NOT NULL`, `extracted_data_json TEXT NOT NULL`, `current_data_json TEXT NOT NULL`, `confidences_json TEXT NOT NULL`, `issues_json TEXT NOT NULL`, `model TEXT NOT NULL`, `prompt_version TEXT NOT NULL`, `latency_ms INTEGER NOT NULL`, `prompt_tokens INTEGER NOT NULL`, `completion_tokens INTEGER NOT NULL`, `cost_usd REAL NOT NULL`, `created_at TEXT NOT NULL`, `updated_at TEXT NOT NULL`.
- `review_events`: `id TEXT PRIMARY KEY`, `invoice_id TEXT NOT NULL REFERENCES invoices(id)`, `action TEXT NOT NULL`, `note TEXT`, `before_data_json TEXT NOT NULL`, `after_data_json TEXT NOT NULL`, `created_at TEXT NOT NULL`.
- `eval_runs`: `run_id TEXT PRIMARY KEY`, `suite_name TEXT NOT NULL`, `model TEXT NOT NULL`, `prompt_version TEXT NOT NULL`, `mode TEXT NOT NULL`, `case_count INTEGER NOT NULL`, `passed_count INTEGER NOT NULL`, `mean_score REAL NOT NULL`, `p50_latency_ms INTEGER NOT NULL`, `p95_latency_ms INTEGER NOT NULL`, `total_prompt_tokens INTEGER NOT NULL`, `total_completion_tokens INTEGER NOT NULL`, `total_cost_usd REAL NOT NULL`, `aborted_by_budget INTEGER NOT NULL`, `extra_metrics_json TEXT NOT NULL`, `created_at TEXT NOT NULL`.
- `eval_case_results`: `id TEXT PRIMARY KEY`, `run_id TEXT NOT NULL REFERENCES eval_runs(run_id)`, `case_id TEXT NOT NULL`, `passed INTEGER NOT NULL`, `score REAL NOT NULL`, `field_scores_json TEXT NOT NULL`, `predicted_json TEXT NOT NULL`, `expected_json TEXT NOT NULL`, `latency_ms INTEGER NOT NULL`, `prompt_tokens INTEGER NOT NULL`, `completion_tokens INTEGER NOT NULL`, `cost_usd REAL NOT NULL`, `error TEXT`, `tags_json TEXT NOT NULL`.

Uploaded original files and normalized page PNGs are saved under `projects/01-invoice-processor/data/uploads/{invoice_id}/page_1.png`, `page_2.png`, etc.

### FastAPI endpoint contract

- `GET /api/health`: returns `{"status": "ok", "openrouter_configured": bool}`.
- `GET /api/models`: returns available models, default model, and per-1M pricing metadata.
- `POST /api/invoices/upload`: multipart `file` plus optional `model` form field (defaults to `OPENROUTER_DEFAULT_MODEL`). Validates MIME/size/page count, renders normalized PNGs, runs extraction and deterministic validation, saves to SQLite, and returns `InvoiceRecord`.
- `GET /api/invoices`: optional `?status=` filter (`needs_review`, `auto_approved`, `approved`, `rejected`). Returns list of invoice summaries ordered newest first plus status counts.
- `GET /api/invoices/{invoice_id}`: returns full `InvoiceRecord` including `review_events`.
- `GET /api/invoices/{invoice_id}/pages/{page_num}`: serves the rendered PNG image (`image/png`) for page `page_num` (1-indexed).
- `POST /api/invoices/{invoice_id}/validate`: accepts an edited `InvoiceData` JSON payload, applies the human-edit confidence rule (`1.0` for fields modified relative to stored `extracted_data`), runs deterministic validation without mutating DB state, and returns `list[ValidationIssue]`, effective confidences, and would-be routing status.
- `POST /api/invoices/{invoice_id}/review`: accepts `{action: "approved" | "rejected" | "edited", data: InvoiceData, note?: str}`. Any existing status (`needs_review`, `auto_approved`, `approved`, `rejected`) may be reviewed or re-reviewed. Re-runs validation after applying human-edit confidences:
  - `action == "edited"`: saves `current_data`, updated `confidences`, and `issues`, keeps `status = "needs_review"`, logs `ReviewEvent(action="edited")`, and returns `InvoiceRecord`.
  - `action == "approved"`: returns HTTP 422 if any `error`-severity validation issue remains; otherwise sets all field confidences to `1.0`, clears `LOW_CONFIDENCE` issues, sets `status = "approved"`, logs `ReviewEvent(action="approved")`, and returns `InvoiceRecord`.
  - `action == "rejected"`: saves `current_data`, updated `confidences`, and `issues`, sets `status = "rejected"`, logs `ReviewEvent(action="rejected")`, and returns `InvoiceRecord`.
- `GET /api/evals/runs`: lists `EvalRunSummary` rows ordered newest first.
- `GET /api/evals/runs/{run_id}`: returns full `EvalRunReport`.
- `POST /api/evals/runs`: accepts `{model?: str, prompt_version?: str, mode: "mock" | "live", max_cost_usd?: float}`. Executes the 16-case golden invoice suite via `eval_harness`, stores the run in SQLite, and returns `EvalRunReport`.
- `GET /api/evals/compare`: accepts `?baseline_run_id=...&candidate_run_id=...` and returns `EvalComparison`.

In development, Vite serves the frontend on port 5173 and proxies `/api` to FastAPI on port 8000. When `projects/01-invoice-processor/frontend/dist/` exists, FastAPI serves static assets and falls back to `index.html` for non-API routes.

### Evaluation scoring rules

Implemented in `projects/01-invoice-processor/backend/src/invoice_processor/eval_suite.py` using `packages/eval_harness/`:

- Top-level fields evaluated (8 fields): `vendor_name`, `invoice_number`, `invoice_date`, `due_date`, `currency`, `subtotal`, `tax`, `total`.
  - String fields (`vendor_name`, `invoice_number`): normalize by trimming, collapsing internal whitespace, lowercasing, and stripping leading `#` on `invoice_number`. Exact match gives `1.0`, else `0.0`.
  - Date fields (`invoice_date`, `due_date`): exact `YYYY-MM-DD` string match (both `None` gives `1.0`).
  - `currency`: case-insensitive 3-letter match (both `None` gives `1.0`).
  - Monetary fields (`subtotal`, `tax`, `total`): both `None` gives `1.0`; both numeric with `abs(pred - exp) <= 0.01` gives `1.0`, else `0.0`.
- Line-item F1: greedy one-to-one matching between predicted and expected `line_items` where `SequenceMatcher(None, norm_pred_desc, norm_exp_desc).ratio() >= 0.70` and `abs(pred_amount - exp_amount) <= 0.01`. Precision, recall, and F1 are computed from matched pairs (when both lists are empty, F1 is `1.0`).
- Overall case score: `0.70 * (sum of 8 top-level field scores / 8.0) + 0.30 * line_item_f1`.
- Routing accuracy (suite extra metric): fraction of cases where the predicted post-validation routing status (`auto_approved` vs `needs_review`) matches `expected_status` in the golden label.
- Case pass rule: `passed = (score >= 0.85) and (predicted_status == expected_status)`.
- Cost guard: before each live case in `eval_harness.runner`, if `max_cost_usd` is set and `cumulative_cost_usd >= max_cost_usd`, stop executing remaining cases, mark `aborted_by_budget = True`, and persist partial results cleanly.

### Synthetic golden dataset (16 cases)

`projects/01-invoice-processor/dataset/generate_dataset.py` builds 16 deterministic invoices (fixed random seed) into `dataset/files/` and ground-truth labels into `dataset/labels/` plus `dataset/manifest.json`:

- 6 clean single-page PDFs with varied layouts (services, hardware, SaaS subscription, logistics, consulting, utilities) -> `expected_status: "auto_approved"`.
- 2 two-page PDFs with itemized tables spanning page 1 and page 2 -> `expected_status: "auto_approved"`.
- 3 noisy or slightly rotated (1 to 3 degrees) scanned PNG/JPG invoices -> `expected_status: "auto_approved"`.
- 1 zero-tax invoice (`tax: 0.00`) and 1 non-USD currency invoice (`EUR` or `GBP`) -> `expected_status: "auto_approved"`.
- 1 invoice with no due date (`due_date: null`) -> `expected_status: "auto_approved"`.
- 2 intentional failure cases: 1 invoice whose printed subtotal/total does not match the sum of line items (`TOTAL_MATH_MISMATCH`) and 1 heavily degraded scan with an obscured/unreadable invoice number (ground-truth `invoice_number: null`, `prompts/v1.txt` instructs the model to return `null` and low confidence when text is unreadable, triggering `REQUIRED_FIELD_MISSING` and `LOW_CONFIDENCE`) -> `expected_status: "needs_review"`.

### Frontend views

Three navigation tabs in a clean, light financial-operations workspace (tabular monospace numerals, high-contrast status pills, no decorative gradients):

1. Upload and Extract: drag-and-drop or file picker (`.pdf`, `.png`, `.jpg`, `.jpeg`, `.webp`), model selector dropdown, upload button, instant extraction result card showing validation issues, confidence badges, extracted fields, and a button to jump directly to that invoice in the Review Queue.
2. Human Review Queue: status filter pills with live counts (`Needs Review`, `Auto-Approved`, `Approved`, `Rejected`, `All`), queue table, and split-pane detail view. Left pane renders the invoice page PNG with page prev/next controls and zoom (`Fit`, `100%`, `150%`). Right pane provides editable inputs for top-level fields and line items, visual highlighting on flagged or low-confidence fields with issue explanations, live validation feedback when editing, Save Draft, Approve, and Reject buttons with optional reviewer note, and a collapsible audit log of past `review_events`.
3. Eval Dashboard: summary cards for the selected run (mean score, routing accuracy, p50/p95 latency, total cost USD), run history table, baseline vs candidate run comparison selector showing field-by-field and case-by-case score/latency/cost deltas, and a Run Eval form allowing `mock` or `live` mode with an explicit `max_cost_usd` cap input.

## Calls made by us

The following implementation defaults were selected for your review and can be changed anytime:

- Default extraction model: `google/gemini-2.5-flash`, with `openai/gpt-4o-mini` and `google/gemini-2.5-flash-lite` available for comparison.
- Supported file types and limits: PDF (up to 5 pages) and PNG/JPG/JPEG/WEBP, up to 10 MB per upload.
- Deterministic thresholds: `0.85` confidence threshold for required fields and totals, `0.02` rounding tolerance for validation math checks, `0.01` numeric tolerance for evaluation scoring.
- Golden dataset size and makeup: 16 synthetic invoices generated deterministically with `reportlab` and `Pillow`.
- Live eval cost guardrail: `EVAL_MAX_COST_USD=0.25` default cap per live benchmark run.
- Storage and PDF rendering: stdlib `sqlite3` database and `pymupdf` (`fitz`) plus `Pillow` to avoid Windows native binary dependencies.
- Eval pass threshold: `passed = (score >= 0.85) and (predicted_status == expected_status)`.
- Human edit confidence and drafts: fields modified during review are treated as confidence `1.0`, Save Draft (`action="edited"`) is supported, and already-reviewed records can be re-reviewed.
- Unreadable fields in golden data: obscured invoice number has ground-truth `invoice_number: null` so `prompts/v1.txt` favors abstention over guessing.

## What is left to the builder

- Frontend styling setup (Tailwind CSS or CSS modules) within the light financial-ops aesthetic described above.
- Internal React component hierarchy and local state management (standard React hooks plus typed `fetch` client).
- Exact prompt text in `projects/01-invoice-processor/backend/prompts/v1.txt` enforcing the schema and calibrated confidence reporting.
- Exact visual formatting details across the 16 generated invoices in `generate_dataset.py`, provided all 16 scenario categories and ground-truth labels match.
