# 01: AI Invoice Processor & Evaluation Workbench

An end-to-end invoice ingestion, structured extraction, deterministic validation, and human-in-the-loop review application paired with a 17-case golden evaluation suite built on `packages/eval_harness/`.

## Architecture

1. Ingestion (`ingest.py`): Accepts PDFs (1 to 5 pages rendered at 150 DPI via `pymupdf`) and PNG/JPG/WEBP images up to 10 MB, normalizes orientation, and caps rendered pages at 1600 px on the longest edge.
2. Multimodal extraction (`extractor.py`, `prompts/v1.txt`): Calls OpenRouter (`google/gemini-2.5-flash` by default, or `openai/gpt-4o-mini` / `google/gemini-2.5-flash-lite`) with strict JSON schema output, markdown-fence stripping, single corrective retry on malformed JSON, and USD cost tracking. Separates printed monetary `tax` from percentage `tax_rate`. Includes an offline `MockExtractor` for zero-cost tests.
3. Deterministic validation (`validator.py`): Audits required fields (`vendor_name`, `invoice_number`, `invoice_date`, `total`), strict `YYYY-MM-DD` dates and `due_date >= invoice_date`, line-item/subtotal/total arithmetic within `0.02` (supporting invoices with monetary `tax`, percentage `tax_rate`, or both), and a `0.85` confidence floor. Any error or low-confidence flag routes the invoice to `needs_review`; clean invoices route to `auto_approved`.
4. Human review queue (`db.py`, `api.py`, `frontend/`): Split-pane UI with page navigation and zoom beside editable fields and line items. Re-runs deterministic checks live as fields change without race conditions, promotes modified fields to human-verified confidence `1.0`, blocks `Approve` via HTTP 422 while error-level issues remain, supports `Save Draft` and `Reject`, and preserves both original extracted JSON and human corrections in `review_events`.
5. Evaluation suite (`eval_suite.py`, `dataset/`): Evaluates 17 deterministic synthetic invoices (single-page PDFs, 2-page PDFs, rotated/noisy scans, zero-tax, EUR currency, missing due date, percentage tax-rate only, math mismatch, and obscured invoice number) using normalized field accuracy (70% weight), greedy line-item F1 (30% weight), and routing accuracy.

## Measured live OpenRouter benchmarks

Run using `prompts/v1.txt` with `--max-cost-usd 0.25`:

| Model | Suite | Run ID | Passed | Mean Score | Routing Accuracy | p50 / p95 Latency | Tokens (Prompt / Completion) | Total Cost (USD) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `google/gemini-2.5-flash` | 17-case (`tax_rate` update) | `5e88ab7ce51c` | 17/17 | 0.9954 | 100.0% | 2311 / 3062 ms | 20,168 / 4,273 | $0.01503 |
| `google/gemini-2.5-flash` | 16-case baseline | `7a1684a66a3a` | 16/16 | 0.9945 | 100.0% | 2225 / 7105 ms | 15,297 / 3,809 | $0.01310 |
| `openai/gpt-4o-mini` | 16-case baseline | `8a6eea9a43bf` | 16/16 | 0.9945 | 100.0% | 4794 / 7274 ms | 472,533 / 4,849 | $0.07068 |

On the 17-case suite, `google/gemini-2.5-flash` cleared every clean invoice, multi-page PDF, noisy scan, the `Tax Rate: 5.00%` invoice (`inv_17_tax_rate_only`), and both failure cases (`inv_15_math_mismatch` flagged for `TOTAL_MATH_MISMATCH`; `inv_16_obscured_scan` abstained with `invoice_number: null` and routed to `needs_review`).

## Running locally

```powershell
# 1. Start backend (serves built frontend/dist if present)
uv run uvicorn invoice_processor.api:app --reload --port 8000

# 2. Optional: start Vite dev server with /api proxy (for frontend hot reload)
cd projects/01-invoice-processor/frontend
npm.cmd run dev
```

## CLI evaluation commands

```powershell
# Offline mock benchmark ($0.00)
uv run python -m invoice_processor.cli eval --mode mock

# Live OpenRouter benchmark with budget guard
uv run python -m invoice_processor.cli eval --mode live --model google/gemini-2.5-flash --max-cost-usd 0.25

# Compare the latest two runs
uv run python -m invoice_processor.cli compare --latest 2
```
