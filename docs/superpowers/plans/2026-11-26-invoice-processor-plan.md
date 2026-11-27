# Build 1: AI invoice processor and shared evaluation harness implementation plan

> For agentic workers: REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

Goal: Build Project 1 of `ai-engineering-portfolio`, a full-stack AI invoice processor paired with a reusable Python evaluation harness (`packages/eval_harness/`), deterministic validation, human review queue, 16-case synthetic golden dataset, and OpenRouter multimodal extraction.

Architecture: A `uv` workspace hosts the domain-agnostic `eval_harness` package alongside `projects/01-invoice-processor/backend` (FastAPI + Pydantic v2 + `pymupdf`/`Pillow` + OpenRouter via `openai` SDK + SQLite). A React/Vite/TypeScript frontend provides Upload and Extract, split-pane Human Review Queue, and Eval Dashboard views, proxying `/api` in development and served from FastAPI `dist/` in production.

Tech Stack: Python 3.13 (`requires-python >= 3.12`), `uv`, FastAPI, Pydantic v2, `openai` SDK, `pymupdf`, `Pillow`, `reportlab`, `pytest`, React 18, Vite, TypeScript, Vitest, Testing Library, SQLite.

Spec: [2026-11-26-invoice-processor-design.md](../../specs/2026-11-26-invoice-processor-design.md)

## Global constraints

- Windows 11 host; pin `.python-version` to `3.13` with `requires-python = ">=3.12"` across workspace packages; invoke Node commands with `npm.cmd` and `npx.cmd` in PowerShell.
- Zero OS binary dependencies (no Poppler, no Tesseract); use `pymupdf` (`fitz`), `Pillow`, `reportlab`, and stdlib `sqlite3`.
- OpenRouter (`https://openrouter.ai/api/v1`) via `openai` Python SDK; `.env` stays gitignored and `OPENROUTER_API_KEY` is never logged or returned by any API endpoint.
- Default model `google/gemini-2.5-flash`; selectable comparison models `openai/gpt-4o-mini` and `google/gemini-2.5-flash-lite`.
- Supported uploads: PDF (1 to 5 pages rendered at 150 DPI) and PNG/JPG/JPEG/WEBP; max 10 MB per upload; longest rendered page edge capped at 1600 px PNG.
- Deterministic validation tolerances: `0.02` for line-item, subtotal, and total math checks; `0.85` confidence floor for `vendor_name`, `invoice_number`, `invoice_date`, `subtotal`, `tax`, `total`, and `line_items`.
- Strict review approval rule: return HTTP 422 if `action == "approved"` is submitted while any `error`-severity issue remains; `warning`-severity `LOW_CONFIDENCE` does not block approval; human-modified fields receive confidence `1.0`.
- Eval scoring and cost guardrails: `0.01` numeric tolerance, `0.70` line-item description `SequenceMatcher` threshold, `score = 0.70 * top_level_avg + 0.30 * line_item_f1`, `passed = (score >= 0.85) and (predicted_status == expected_status)`, default live cost cap `EVAL_MAX_COST_USD=0.25`, and zero live OpenRouter calls in `pytest`.

## Review focus

1. Corrupted or disguised non-PDF/non-image uploads (e.g., random bytes with `.pdf` or `.png` extension) must return HTTP 400 (`IngestionError`), never an unhandled `fitz` or `Pillow` exception (pinned in Task 3).
2. OpenRouter returning markdown-fenced JSON or malformed JSON must parse cleanly or trigger one corrective retry before raising `ExtractionError` (pinned in Task 5).
3. Submitting `action == "approved"` while `error`-severity issues remain must return HTTP 422 from the backend and disable Approve with an inline explanation in the UI until fixed (pinned in Tasks 8 and 9).
4. Live eval run hitting `max_cost_usd` mid-suite and later being compared against a full 16-case baseline must stop cleanly with `aborted_by_budget=True` and `compare_runs` must handle missing `case_id`s without `KeyError` (pinned in Tasks 1 and 2).
5. Floating-point boundaries (`0.02` passes, `0.03` fails), whitespace-only required strings, and impossible calendar dates like `2026-02-30` must all trigger deterministic `ValidationIssue` entries (pinned in Task 4).

---

### Task 1: Monorepo uv workspace and eval_harness types, metrics, and runner

Files:
- Create: `.python-version`
- Create: `pyproject.toml`
- Create: `packages/eval_harness/pyproject.toml`
- Create: `packages/eval_harness/src/eval_harness/__init__.py`
- Create: `packages/eval_harness/src/eval_harness/types.py`
- Create: `packages/eval_harness/src/eval_harness/metrics.py`
- Create: `packages/eval_harness/src/eval_harness/runner.py`
- Test: `packages/eval_harness/tests/test_runner_and_metrics.py`

Interfaces:
- Produces (`eval_harness.types`):
  - `EvalCase(BaseModel)`: `case_id: str`, `input_ref: str`, `expected: dict[str, Any]`, `tags: list[str] = Field(default_factory=list)`
  - `PredictionOutput(BaseModel)`: `predicted: dict[str, Any]`, `latency_ms: int`, `prompt_tokens: int = 0`, `completion_tokens: int = 0`, `cost_usd: float = 0.0`
  - `ScorerResult(BaseModel)`: `passed: bool`, `score: float`, `field_scores: dict[str, float]`
  - `EvalCaseResult(BaseModel)`: `case_id: str`, `passed: bool`, `score: float`, `field_scores: dict[str, float]`, `predicted: dict[str, Any]`, `expected: dict[str, Any]`, `latency_ms: int`, `prompt_tokens: int`, `completion_tokens: int`, `cost_usd: float`, `error: str | None = None`, `tags: list[str] = Field(default_factory=list)`
  - `EvalRunSummary(BaseModel)`: `run_id: str`, `suite_name: str`, `model: str`, `prompt_version: str`, `mode: Literal["mock", "live"]`, `case_count: int`, `passed_count: int`, `mean_score: float`, `p50_latency_ms: int`, `p95_latency_ms: int`, `total_prompt_tokens: int`, `total_completion_tokens: int`, `total_cost_usd: float`, `aborted_by_budget: bool`, `created_at: str`, `extra_metrics: dict[str, float] = Field(default_factory=dict)`
  - `EvalRunReport(BaseModel)`: `summary: EvalRunSummary`, `results: list[EvalCaseResult]`
  - `EvalComparison(BaseModel)`: `baseline: EvalRunSummary`, `candidate: EvalRunSummary`, `score_delta: float`, `latency_p50_delta_ms: int`, `cost_delta_usd: float`, `case_diffs: list[dict[str, Any]]`, `markdown_report: str`
- Produces (`eval_harness.metrics`):
  - `percentile_int(values: list[int], pct: float) -> int`
  - `summarize_run(run_id: str, suite_name: str, model: str, prompt_version: str, mode: Literal["mock", "live"], results: list[EvalCaseResult], aborted_by_budget: bool, created_at: str, extra_metrics: dict[str, float] | None = None) -> EvalRunSummary`
- Produces (`eval_harness.runner`):
  - `run_eval_suite(suite_name: str, cases: list[EvalCase], predictor: Callable[[EvalCase], PredictionOutput], scorer: Callable[[EvalCase, PredictionOutput], ScorerResult], *, model: str, prompt_version: str, mode: Literal["mock", "live"], max_cost_usd: float | None = None, extra_metrics_fn: Callable[[list[EvalCaseResult]], dict[str, float]] | None = None) -> EvalRunReport`

- [ ] **Step 1: Write the failing test**

Create `packages/eval_harness/tests/test_runner_and_metrics.py`:

```python
import pytest

from eval_harness.metrics import percentile_int
from eval_harness.runner import run_eval_suite
from eval_harness.types import EvalCase, PredictionOutput, ScorerResult


def test_percentile_empty_single_and_multi() -> None:
    assert percentile_int([], 50) == 0
    assert percentile_int([120], 95) == 120
    assert percentile_int([10, 20, 30, 40, 50], 50) == 30
    assert percentile_int([10, 20, 30, 40, 50], 95) == 50


def test_runner_isolates_predictor_exception() -> None:
    cases = [
        EvalCase(case_id="c1", input_ref="f1", expected={"x": 1}),
        EvalCase(case_id="c2", input_ref="f2", expected={"x": 2}),
    ]

    def predictor(case: EvalCase) -> PredictionOutput:
        if case.case_id == "c1":
            raise RuntimeError("boom")
        return PredictionOutput(predicted={"x": 2}, latency_ms=50, prompt_tokens=10, completion_tokens=5, cost_usd=0.01)

    def scorer(case: EvalCase, pred: PredictionOutput) -> ScorerResult:
        ok = pred.predicted == case.expected
        return ScorerResult(passed=ok, score=1.0 if ok else 0.0, field_scores={"x": 1.0 if ok else 0.0})

    report = run_eval_suite("s", cases, predictor, scorer, model="m", prompt_version="v1", mode="mock")
    assert report.summary.case_count == 2
    assert report.summary.passed_count == 1
    assert report.results[0].error == "RuntimeError: boom"
    assert report.results[0].passed is False
    assert report.results[1].passed is True


def test_runner_aborts_when_budget_cap_reached() -> None:
    cases = [EvalCase(case_id=f"c{i}", input_ref=f"f{i}", expected={}) for i in range(4)]

    def predictor(case: EvalCase) -> PredictionOutput:
        return PredictionOutput(predicted={}, latency_ms=25, prompt_tokens=100, completion_tokens=20, cost_usd=0.06)

    def scorer(case: EvalCase, pred: PredictionOutput) -> ScorerResult:
        return ScorerResult(passed=True, score=1.0, field_scores={})

    report = run_eval_suite(
        "s", cases, predictor, scorer, model="m", prompt_version="v1", mode="live", max_cost_usd=0.10
    )
    assert report.summary.aborted_by_budget is True
    assert report.summary.case_count == 2
    assert report.summary.total_cost_usd == pytest.approx(0.12)


def test_runner_aggregates_tokens_cost_and_extra_metrics() -> None:
    cases = [
        EvalCase(case_id="c1", input_ref="f1", expected={}),
        EvalCase(case_id="c2", input_ref="f2", expected={}),
    ]
    report = run_eval_suite(
        "s",
        cases,
        lambda c: PredictionOutput(predicted={"id": c.case_id}, latency_ms=100, prompt_tokens=15, completion_tokens=5, cost_usd=0.002),
        lambda c, p: ScorerResult(passed=True, score=0.9, field_scores={"a": 0.9}),
        model="m",
        prompt_version="v1",
        mode="mock",
        extra_metrics_fn=lambda res: {"routing_accuracy": 1.0 if len(res) == 2 else 0.0},
    )
    assert report.summary.total_prompt_tokens == 30
    assert report.summary.total_completion_tokens == 10
    assert report.summary.mean_score == pytest.approx(0.9)
    assert report.summary.extra_metrics["routing_accuracy"] == pytest.approx(1.0)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest packages/eval_harness/tests/test_runner_and_metrics.py -v`
Expected: FAIL because workspace/package and `eval_harness` modules do not exist yet.

- [ ] **Step 3: Scaffold root `uv` workspace and implement `types.py`, `metrics.py`, `runner.py`**

Create `.python-version` (`3.13`), root `pyproject.toml` (`[tool.uv.workspace]` members `packages/*` and `projects/*/backend`, plus pytest dev dependency), and `packages/eval_harness/pyproject.toml` (`pydantic>=2.9,<3`, `requires-python = ">=3.12"`).
Implement `types.py`, `metrics.py`, `runner.py`, and `__init__.py` matching the exact signatures above. In `runner.py`, check `max_cost_usd is not None and cumulative_cost >= max_cost_usd` before invoking `predictor` on the next case; catch `Exception as exc` around `predictor`/`scorer` so one failed case records `error=f"{type(exc).__name__}: {exc}"` with `passed=False`, `score=0.0`.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv sync && uv run pytest packages/eval_harness/tests/test_runner_and_metrics.py -v`
Expected: PASS (4 passed).

- [ ] **Step 5: Commit**

```bash
git add .python-version pyproject.toml uv.lock packages/eval_harness/
git commit -m "feat(eval-harness): scaffold uv workspace and core eval runner"
```

---

### Task 2: eval_harness SQLite store and run comparator

Files:
- Create: `packages/eval_harness/src/eval_harness/store.py`
- Create: `packages/eval_harness/src/eval_harness/compare.py`
- Modify: `packages/eval_harness/src/eval_harness/__init__.py`
- Test: `packages/eval_harness/tests/test_store_and_compare.py`

Interfaces:
- Consumes (`eval_harness.types`): `EvalCaseResult`, `EvalRunSummary`, `EvalRunReport`, `EvalComparison`
- Produces (`eval_harness.store`):
  - `EvalStore(db_path: Path | str)`: `init_schema() -> None`, `save_run(report: EvalRunReport) -> None`, `list_runs(suite_name: str | None = None) -> list[EvalRunSummary]`, `get_run(run_id: str) -> EvalRunReport | None`
- Produces (`eval_harness.compare`):
  - `compare_runs(baseline: EvalRunReport, candidate: EvalRunReport) -> EvalComparison`

- [ ] **Step 1: Write the failing test**

Create `packages/eval_harness/tests/test_store_and_compare.py`:

```python
from pathlib import Path
import pytest

from eval_harness.compare import compare_runs
from eval_harness.store import EvalStore
from eval_harness.types import EvalCaseResult, EvalRunReport, EvalRunSummary


def _make_report(run_id: str, created_at: str, scores: list[tuple[str, float]], aborted: bool = False) -> EvalRunReport:
    results = [
        EvalCaseResult(
            case_id=cid,
            passed=sc >= 0.85,
            score=sc,
            field_scores={"total": sc},
            predicted={"total": 100.0},
            expected={"total": 100.0},
            latency_ms=100,
            prompt_tokens=10,
            completion_tokens=5,
            cost_usd=0.001,
            tags=[],
        )
        for cid, sc in scores
    ]
    mean = sum(s for _, s in scores) / len(scores) if scores else 0.0
    summary = EvalRunSummary(
        run_id=run_id,
        suite_name="invoice-golden-v1",
        model="google/gemini-2.5-flash",
        prompt_version="v1",
        mode="mock",
        case_count=len(results),
        passed_count=sum(1 for r in results if r.passed),
        mean_score=mean,
        p50_latency_ms=100,
        p95_latency_ms=120,
        total_prompt_tokens=10 * len(results),
        total_completion_tokens=5 * len(results),
        total_cost_usd=0.001 * len(results),
        aborted_by_budget=aborted,
        created_at=created_at,
        extra_metrics={"routing_accuracy": 1.0},
    )
    return EvalRunReport(summary=summary, results=results)


def test_store_roundtrip_and_ordering(tmp_path: Path) -> None:
    store = EvalStore(tmp_path / "evals.db")
    store.init_schema()
    r1 = _make_report("run-1", "2026-11-26T10:00:00Z", [("c1", 0.8), ("c2", 1.0)])
    r2 = _make_report("run-2", "2026-11-26T11:00:00Z", [("c1", 1.0), ("c2", 1.0)])
    store.save_run(r1)
    store.save_run(r2)

    runs = store.list_runs()
    assert [r.run_id for r in runs] == ["run-2", "run-1"]
    loaded = store.get_run("run-1")
    assert loaded is not None
    assert loaded.summary.mean_score == pytest.approx(0.9)
    assert len(loaded.results) == 2
    assert store.get_run("missing") is None


def test_compare_runs_computes_deltas_and_markdown() -> None:
    base = _make_report("base", "2026-11-26T10:00:00Z", [("c1", 0.7), ("c2", 1.0)])
    cand = _make_report("cand", "2026-11-26T11:00:00Z", [("c1", 0.95), ("c2", 1.0)])
    diff = compare_runs(base, cand)
    assert diff.score_delta == pytest.approx(0.125)
    assert len(diff.case_diffs) == 2
    assert "c1" in diff.markdown_report
    assert "base" in diff.markdown_report and "cand" in diff.markdown_report


def test_compare_runs_handles_partial_budget_aborted_candidate() -> None:
    base = _make_report("base", "2026-11-26T10:00:00Z", [("c1", 0.8), ("c2", 0.9)])
    cand = _make_report("cand", "2026-11-26T11:00:00Z", [("c1", 1.0)], aborted=True)
    diff = compare_runs(base, cand)
    by_id = {d["case_id"]: d for d in diff.case_diffs}
    assert by_id["c1"]["delta"] == pytest.approx(0.2)
    assert by_id["c2"]["candidate_score"] is None
    assert by_id["c2"]["delta"] is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest packages/eval_harness/tests/test_store_and_compare.py -v`
Expected: FAIL with `ModuleNotFoundError` for `eval_harness.store`.

- [ ] **Step 3: Implement `store.py`, `compare.py`, and re-export in `__init__.py`**

Use stdlib `sqlite3` with `CREATE TABLE IF NOT EXISTS eval_runs` and `eval_case_results` matching the spec schema. In `compare_runs`, compute the union of `case_id`s across baseline and candidate without assuming equal lengths, emit `candidate_score: None` / `delta: None` when missing from a budget-aborted run, and format a concise Markdown summary table.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest packages/eval_harness/tests/test_store_and_compare.py -v`
Expected: PASS (3 passed).

- [ ] **Step 5: Commit**

```bash
git add packages/eval_harness/
git commit -m "feat(eval-harness): add SQLite store and run comparator"
```

---

### Task 3: Invoice backend config, Pydantic models, and document ingestion

Files:
- Create: `projects/01-invoice-processor/backend/pyproject.toml`
- Create: `projects/01-invoice-processor/backend/src/invoice_processor/__init__.py`
- Create: `projects/01-invoice-processor/backend/src/invoice_processor/config.py`
- Create: `projects/01-invoice-processor/backend/src/invoice_processor/models.py`
- Create: `projects/01-invoice-processor/backend/src/invoice_processor/ingest.py`
- Test: `projects/01-invoice-processor/backend/tests/test_ingest.py`

Interfaces:
- Consumes: `eval_harness` (workspace editable dependency)
- Produces (`invoice_processor.config`):
  - `Settings(BaseModel)`: `openrouter_api_key: str`, `default_model: str`, `db_path: Path`, `uploads_dir: Path`, `dataset_dir: Path`, `prompts_dir: Path`, `frontend_dist_dir: Path`, `eval_max_cost_usd: float`; `load_settings(repo_root: Path | None = None) -> Settings`
- Produces (`invoice_processor.models`):
  - `LineItem`, `InvoiceData`, `FieldConfidences`, `ValidationIssue`, `ExtractionResult`, `ReviewEvent`, `InvoiceSummary`, `InvoiceRecord`, `ModelInfo`, `ValidateRequest`, `ValidateResponse`, `ReviewRequest`, `RunEvalRequest`
- Produces (`invoice_processor.ingest`):
  - `IngestionError(Exception)` with `.status_code: int` and `.message: str`
  - `IngestedDocument(BaseModel)` with `filename: str`, `mime_type: str`, `page_count: int`, `page_png_bytes: list[bytes]`
  - `ingest_invoice_bytes(filename: str, content: bytes, content_type: str | None = None) -> IngestedDocument`
  - `save_rendered_pages(uploads_dir: Path, invoice_id: str, original_filename: str, original_bytes: bytes, page_png_bytes: list[bytes]) -> list[Path]`

- [ ] **Step 1: Write the failing test**

Create `projects/01-invoice-processor/backend/tests/test_ingest.py`:

```python
import io
import fitz
from PIL import Image
import pytest

from invoice_processor.ingest import IngestionError, ingest_invoice_bytes


def _make_pdf(num_pages: int) -> bytes:
    doc = fitz.open()
    for i in range(num_pages):
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 72), f"Invoice Page {i + 1}")
    return doc.tobytes()


def _make_png(width: int, height: int) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=(255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


def test_ingest_pdf_single_and_multipage() -> None:
    doc = ingest_invoice_bytes("inv.pdf", _make_pdf(2), "application/pdf")
    assert doc.page_count == 2
    assert len(doc.page_png_bytes) == 2
    assert doc.mime_type == "application/pdf"


def test_ingest_rejects_over_5_pages() -> None:
    with pytest.raises(IngestionError) as exc:
        ingest_invoice_bytes("long.pdf", _make_pdf(6), "application/pdf")
    assert exc.value.status_code == 400


def test_ingest_rejects_over_10mb() -> None:
    oversized = b"x" * (10 * 1024 * 1024 + 1)
    with pytest.raises(IngestionError) as exc:
        ingest_invoice_bytes("big.pdf", oversized, "application/pdf")
    assert exc.value.status_code == 413


def test_ingest_rejects_corrupted_bytes_and_bad_mime() -> None:
    with pytest.raises(IngestionError) as exc1:
        ingest_invoice_bytes("fake.pdf", b"not actually a pdf", "application/pdf")
    assert exc1.value.status_code == 400

    with pytest.raises(IngestionError) as exc2:
        ingest_invoice_bytes("fake.png", b"not an image", "image/png")
    assert exc2.value.status_code == 400

    with pytest.raises(IngestionError) as exc3:
        ingest_invoice_bytes("notes.txt", b"hello", "text/plain")
    assert exc3.value.status_code == 400


def test_ingest_resizes_large_image_to_max_1600px() -> None:
    doc = ingest_invoice_bytes("huge.png", _make_png(3200, 1800), "image/png")
    assert doc.page_count == 1
    img = Image.open(io.BytesIO(doc.page_png_bytes[0]))
    assert max(img.size) == 1600
    assert img.size == (1600, 900)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest projects/01-invoice-processor/backend/tests/test_ingest.py -v`
Expected: FAIL because package and modules do not exist.

- [ ] **Step 3: Create backend `pyproject.toml` and implement `config.py`, `models.py`, `ingest.py`**

Add `fastapi>=0.115`, `uvicorn[standard]>=0.32`, `python-multipart>=0.0.12`, `pydantic>=2.9,<3`, `python-dotenv>=1.0`, `openai>=1.55`, `pymupdf>=1.24`, `pillow>=11.0`, `reportlab>=4.2`, `httpx>=0.27`, and workspace dependency `eval-harness` to `projects/01-invoice-processor/backend/pyproject.toml`. Run `uv sync`.
In `ingest.py`: check byte length (`> 10 * 1024 * 1024` raises `IngestionError(413, ...)`), validate extension/MIME (`pdf`, `png`, `jpg`, `jpeg`, `webp`), render PDF pages at `dpi=150` via `fitz`, apply EXIF orientation (`ImageOps.exif_transpose`) on images, cap longest edge to `1600` px with `Image.Resampling.LANCZOS`, and wrap `fitz`/Pillow parse failures into `IngestionError(400, ...)`.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv sync && uv run pytest projects/01-invoice-processor/backend/tests/test_ingest.py -v`
Expected: PASS (5 passed).

- [ ] **Step 5: Commit**

```bash
git add uv.lock pyproject.toml projects/01-invoice-processor/backend/
git commit -m "feat(invoice): add backend models, config, and PDF/image ingestion"
```

---

### Task 4: Deterministic validator and human-edit confidence engine

Files:
- Create: `projects/01-invoice-processor/backend/src/invoice_processor/validator.py`
- Test: `projects/01-invoice-processor/backend/tests/test_validator.py`

Interfaces:
- Consumes (`invoice_processor.models`): `InvoiceData`, `FieldConfidences`, `ValidationIssue`
- Produces (`invoice_processor.validator`):
  - `CONFIDENCE_THRESHOLD = 0.85`
  - `MATH_TOLERANCE = 0.02`
  - `validate_invoice(data: InvoiceData, confidences: FieldConfidences) -> tuple[list[ValidationIssue], Literal["auto_approved", "needs_review"]]`
  - `apply_human_edit_confidences(extracted: InvoiceData, edited: InvoiceData, confidences: FieldConfidences) -> FieldConfidences`
  - `all_verified_confidences() -> FieldConfidences`
  - `has_error_issues(issues: list[ValidationIssue]) -> bool`

- [ ] **Step 1: Write the failing test**

Create `projects/01-invoice-processor/backend/tests/test_validator.py`:

```python
from invoice_processor.models import FieldConfidences, InvoiceData, LineItem
from invoice_processor.validator import (
    apply_human_edit_confidences,
    has_error_issues,
    validate_invoice,
)


def _high_conf() -> FieldConfidences:
    return FieldConfidences(
        vendor_name=0.98,
        invoice_number=0.97,
        invoice_date=0.96,
        due_date=0.95,
        currency=0.99,
        subtotal=0.95,
        tax=0.95,
        total=0.98,
        line_items=0.94,
    )


def _valid_invoice() -> InvoiceData:
    return InvoiceData(
        vendor_name="Northwind Logistics",
        invoice_number="INV-1042",
        invoice_date="2026-11-01",
        due_date="2026-12-01",
        currency="USD",
        line_items=[
            LineItem(description="Freight", quantity=2.0, unit_price=50.0, amount=100.0),
            LineItem(description="Handling", quantity=1.0, unit_price=25.0, amount=25.0),
        ],
        subtotal=125.0,
        tax=12.5,
        total=137.5,
    )


def test_valid_invoice_auto_approves() -> None:
    issues, status = validate_invoice(_valid_invoice(), _high_conf())
    assert issues == []
    assert status == "auto_approved"


def test_missing_or_whitespace_required_fields() -> None:
    inv = _valid_invoice().model_copy(update={"vendor_name": "   ", "invoice_number": None})
    issues, status = validate_invoice(inv, _high_conf())
    fields = {i.field for i in issues if i.code == "REQUIRED_FIELD_MISSING"}
    assert fields == {"vendor_name", "invoice_number"}
    assert status == "needs_review"
    assert has_error_issues(issues) is True


def test_invalid_date_and_due_before_invoice_date() -> None:
    bad_cal = _valid_invoice().model_copy(update={"invoice_date": "2026-02-30"})
    issues1, _ = validate_invoice(bad_cal, _high_conf())
    assert any(i.code == "INVALID_DATE_FORMAT" and i.field == "invoice_date" for i in issues1)

    reversed_dates = _valid_invoice().model_copy(update={"due_date": "2026-10-15"})
    issues2, _ = validate_invoice(reversed_dates, _high_conf())
    assert any(i.code == "DUE_BEFORE_INVOICE_DATE" and i.field == "due_date" for i in issues2)


def test_math_tolerances_002_pass_003_fail() -> None:
    inv_pass = _valid_invoice().model_copy(update={"total": 137.52})
    issues_pass, status_pass = validate_invoice(inv_pass, _high_conf())
    assert issues_pass == []
    assert status_pass == "auto_approved"

    inv_fail = _valid_invoice().model_copy(update={"total": 137.53})
    issues_fail, status_fail = validate_invoice(inv_fail, _high_conf())
    assert any(i.code == "TOTAL_MATH_MISMATCH" for i in issues_fail)
    assert status_fail == "needs_review"

    line_fail = _valid_invoice().model_copy(
        update={"line_items": [LineItem(description="A", quantity=3.0, unit_price=10.0, amount=31.0)], "subtotal": 31.0, "tax": 0.0, "total": 31.0}
    )
    issues_line, _ = validate_invoice(line_fail, _high_conf())
    assert any(i.code == "LINE_ITEM_MATH_MISMATCH" and i.field == "line_items[0]" for i in issues_line)


def test_null_tax_treated_as_zero() -> None:
    inv = _valid_invoice().model_copy(update={"tax": None, "total": 125.0})
    issues, status = validate_invoice(inv, _high_conf())
    assert issues == []
    assert status == "auto_approved"


def test_low_confidence_routes_to_needs_review() -> None:
    conf = _high_conf().model_copy(update={"total": 0.72})
    issues, status = validate_invoice(_valid_invoice(), conf)
    assert len(issues) == 1
    assert issues[0].code == "LOW_CONFIDENCE"
    assert issues[0].severity == "warning"
    assert has_error_issues(issues) is False
    assert status == "needs_review"


def test_human_edit_promotes_only_changed_field_confidence() -> None:
    extracted = _valid_invoice()
    edited = extracted.model_copy(update={"invoice_number": "INV-1043"})
    conf = _high_conf().model_copy(update={"invoice_number": 0.60, "total": 0.70})
    updated = apply_human_edit_confidences(extracted, edited, conf)
    assert updated.invoice_number == 1.0
    assert updated.total == 0.70
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest projects/01-invoice-processor/backend/tests/test_validator.py -v`
Expected: FAIL with `ModuleNotFoundError` for `invoice_processor.validator`.

- [ ] **Step 3: Implement `validator.py`**

Implement all 7 deterministic checks from the spec (`REQUIRED_FIELD_MISSING`, `INVALID_DATE_FORMAT`, `DUE_BEFORE_INVOICE_DATE`, `LINE_ITEM_MATH_MISMATCH`, `SUBTOTAL_MATH_MISMATCH`, `TOTAL_MATH_MISMATCH`, `LOW_CONFIDENCE`) using `datetime.date.fromisoformat` for strict calendar validation and exact `0.02` / `0.85` thresholds.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest projects/01-invoice-processor/backend/tests/test_validator.py -v`
Expected: PASS (7 passed).

- [ ] **Step 5: Commit**

```bash
git add projects/01-invoice-processor/backend/
git commit -m "feat(invoice): add deterministic invoice validator and edit confidence rules"
```

---

### Task 5: OpenRouter multimodal extractor, versioned prompt, and mock extractor

Files:
- Create: `projects/01-invoice-processor/backend/prompts/v1.txt`
- Create: `projects/01-invoice-processor/backend/src/invoice_processor/extractor.py`
- Test: `projects/01-invoice-processor/backend/tests/test_extractor.py`

Interfaces:
- Consumes: `invoice_processor.models`, `invoice_processor.validator`
- Produces (`invoice_processor.extractor`):
  - `SUPPORTED_MODELS: list[ModelInfo]` (`google/gemini-2.5-flash`, `openai/gpt-4o-mini`, `google/gemini-2.5-flash-lite`)
  - `ExtractionError(Exception)`
  - `compute_cost_usd(model: str, prompt_tokens: int, completion_tokens: int, reported_cost: float | None = None) -> float`
  - `parse_extraction_json(raw_text: str) -> tuple[InvoiceData, FieldConfidences]`
  - `ExtractorProtocol` with `extract(page_png_bytes: list[bytes], *, model: str, prompt_version: str = "v1", filename: str = "") -> ExtractionResult`
  - `OpenRouterExtractor(api_key: str, prompts_dir: Path, client: Any | None = None)`
  - `MockExtractor(dataset_dir: Path | None = None)`

- [ ] **Step 1: Write the failing test**

Create `projects/01-invoice-processor/backend/tests/test_extractor.py`:

```python
import json
from pathlib import Path
from types import SimpleNamespace
import pytest

from invoice_processor.extractor import (
    ExtractionError,
    MockExtractor,
    OpenRouterExtractor,
    compute_cost_usd,
    parse_extraction_json,
)


def _sample_payload(total: float = 137.5) -> str:
    return json.dumps({
        "data": {
            "vendor_name": "Acme Corp",
            "invoice_number": "INV-1",
            "invoice_date": "2026-11-01",
            "due_date": "2026-12-01",
            "currency": "USD",
            "line_items": [{"description": "Service", "quantity": 1, "unit_price": 125.0, "amount": 125.0}],
            "subtotal": 125.0,
            "tax": 12.5,
            "total": total,
        },
        "confidences": {
            "vendor_name": 0.99, "invoice_number": 0.99, "invoice_date": 0.98,
            "due_date": 0.95, "currency": 0.99, "subtotal": 0.97,
            "tax": 0.96, "total": 0.99, "line_items": 0.95,
        },
    })


def test_parse_plain_and_markdown_fenced_json() -> None:
    fenced = f"```json\n{_sample_payload()}\n```"
    data, conf = parse_extraction_json(fenced)
    assert data.vendor_name == "Acme Corp"
    assert conf.total == pytest.approx(0.99)


def test_openrouter_extractor_retries_once_on_malformed_json(tmp_path: Path) -> None:
    (tmp_path / "v1.txt").write_text("Extract invoice JSON.", encoding="utf-8")
    responses = iter(["not valid json", _sample_payload()])

    class FakeCompletions:
        def create(self, **kwargs):
            text = next(responses)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
                usage=SimpleNamespace(prompt_tokens=200, completion_tokens=50, cost=0.0005),
            )

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
    ext = OpenRouterExtractor(api_key="test-key", prompts_dir=tmp_path, client=fake_client)
    result = ext.extract([b"fake-png"], model="google/gemini-2.5-flash", prompt_version="v1")
    assert result.data.invoice_number == "INV-1"
    assert result.prompt_tokens == 400
    assert result.completion_tokens == 100
    assert result.cost_usd == pytest.approx(0.001)


def test_openrouter_extractor_raises_after_failed_retry(tmp_path: Path) -> None:
    (tmp_path / "v1.txt").write_text("Extract invoice JSON.", encoding="utf-8")

    class AlwaysBad:
        def create(self, **kwargs):
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="still broken"))],
                usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5),
            )

    ext = OpenRouterExtractor(api_key="k", prompts_dir=tmp_path, client=SimpleNamespace(chat=SimpleNamespace(completions=AlwaysBad())))
    with pytest.raises(ExtractionError):
        ext.extract([b"fake-png"], model="google/gemini-2.5-flash")


def test_openrouter_extractor_rejects_unsupported_model(tmp_path: Path) -> None:
    (tmp_path / "v1.txt").write_text("Extract.", encoding="utf-8")
    ext = OpenRouterExtractor(api_key="k", prompts_dir=tmp_path, client=SimpleNamespace())
    with pytest.raises(ExtractionError):
        ext.extract([b"png"], model="unknown/model")


def test_compute_cost_prefers_reported_and_falls_back_to_table() -> None:
    assert compute_cost_usd("google/gemini-2.5-flash", 1000, 100, reported_cost=0.0123) == pytest.approx(0.0123)
    fallback = compute_cost_usd("google/gemini-2.5-flash", 1_000_000, 1_000_000, reported_cost=None)
    assert fallback == pytest.approx(0.30 + 2.50)


def test_mock_extractor_offline_zero_cost() -> None:
    ext = MockExtractor()
    res = ext.extract([b"png"], model="google/gemini-2.5-flash", filename="sample_invoice.pdf")
    assert res.cost_usd == 0.0
    assert res.data.vendor_name is not None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest projects/01-invoice-processor/backend/tests/test_extractor.py -v`
Expected: FAIL with `ModuleNotFoundError` for `invoice_processor.extractor`.

- [ ] **Step 3: Write `prompts/v1.txt` and implement `extractor.py`**

In `prompts/v1.txt`, specify the exact JSON schema (`data` and `confidences`), instruct the model to return `null` with low confidence (`< 0.5`) when text is obscured or unreadable rather than guessing, and report numbers directly from the page without silently fixing math discrepancies.
In `extractor.py`, send base64 PNG data URLs via `client.chat.completions.create`, pass `response_format={"type": "json_schema", ...}`, strip markdown code fences if present, perform one corrective retry when `parse_extraction_json` fails, run `validate_invoice` on the parsed output, and aggregate tokens/latency/cost across attempts. `MockExtractor` returns deterministic `ExtractionResult` payloads (and can read matching ground-truth labels when `dataset_dir` is provided for zero-cost offline eval tests).

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest projects/01-invoice-processor/backend/tests/test_extractor.py -v`
Expected: PASS (6 passed).

- [ ] **Step 5: Commit**

```bash
git add projects/01-invoice-processor/backend/
git commit -m "feat(invoice): add OpenRouter multimodal extractor, v1 prompt, and mock extractor"
```

---

### Task 6: SQLite invoice and review-event repository

Files:
- Create: `projects/01-invoice-processor/backend/src/invoice_processor/db.py`
- Test: `projects/01-invoice-processor/backend/tests/test_db.py`

Interfaces:
- Consumes (`invoice_processor.models`): `InvoiceData`, `FieldConfidences`, `ValidationIssue`, `ReviewEvent`, `InvoiceSummary`, `InvoiceRecord`
- Produces (`invoice_processor.db`):
  - `InvoiceRepository(db_path: Path | str)`:
    - `init_schema() -> None`
    - `create_invoice(record: InvoiceRecord) -> InvoiceRecord`
    - `get_invoice(invoice_id: str) -> InvoiceRecord | None`
    - `list_invoices(status: str | None = None) -> tuple[list[InvoiceSummary], dict[str, int]]`
    - `update_after_review(invoice_id: str, *, status: str, current_data: InvoiceData, confidences: FieldConfidences, issues: list[ValidationIssue], action: Literal["approved", "rejected", "edited"], note: str | None) -> InvoiceRecord`

- [ ] **Step 1: Write the failing test**

Create `projects/01-invoice-processor/backend/tests/test_db.py`:

```python
from pathlib import Path
from invoice_processor.db import InvoiceRepository
from invoice_processor.models import FieldConfidences, InvoiceData, InvoiceRecord, ValidationIssue


def _record(inv_id: str, status: str, created_at: str) -> InvoiceRecord:
    data = InvoiceData(
        vendor_name="Vendor A", invoice_number=f"INV-{inv_id}",
        invoice_date="2026-11-01", due_date="2026-12-01", currency="USD",
        line_items=[], subtotal=100.0, tax=0.0, total=100.0,
    )
    conf = FieldConfidences(
        vendor_name=0.95, invoice_number=0.95, invoice_date=0.95, due_date=0.95,
        currency=0.95, subtotal=0.95, tax=0.95, total=0.95, line_items=0.95,
    )
    return InvoiceRecord(
        id=inv_id, filename=f"{inv_id}.pdf", mime_type="application/pdf", page_count=1,
        status=status, extracted_data=data, current_data=data, confidences=conf,
        issues=[], model="google/gemini-2.5-flash", prompt_version="v1",
        latency_ms=120, prompt_tokens=50, completion_tokens=20, cost_usd=0.001,
        created_at=created_at, updated_at=created_at, review_events=[],
    )


def test_create_and_fetch_invoice_roundtrip(tmp_path: Path) -> None:
    repo = InvoiceRepository(tmp_path / "invoices.db")
    repo.init_schema()
    repo.create_invoice(_record("1", "auto_approved", "2026-11-26T10:00:00Z"))
    loaded = repo.get_invoice("1")
    assert loaded is not None
    assert loaded.extracted_data.vendor_name == "Vendor A"
    assert repo.get_invoice("missing") is None


def test_list_filters_and_status_counts(tmp_path: Path) -> None:
    repo = InvoiceRepository(tmp_path / "invoices.db")
    repo.init_schema()
    repo.create_invoice(_record("1", "needs_review", "2026-11-26T10:00:00Z"))
    repo.create_invoice(_record("2", "auto_approved", "2026-11-26T11:00:00Z"))

    all_items, counts = repo.list_invoices()
    assert [i.id for i in all_items] == ["2", "1"]
    assert counts["needs_review"] == 1
    assert counts["auto_approved"] == 1
    assert counts["all"] == 2

    only_review, _ = repo.list_invoices(status="needs_review")
    assert [i.id for i in only_review] == ["1"]


def test_review_preserves_extracted_data_and_appends_audit_events(tmp_path: Path) -> None:
    repo = InvoiceRepository(tmp_path / "invoices.db")
    repo.init_schema()
    rec = _record("1", "needs_review", "2026-11-26T10:00:00Z")
    repo.create_invoice(rec)

    fixed = rec.current_data.model_copy(update={"total": 105.0})
    updated = repo.update_after_review(
        "1",
        status="approved",
        current_data=fixed,
        confidences=rec.confidences,
        issues=[],
        action="approved",
        note="Fixed total from scan",
    )
    assert updated.extracted_data.total == 100.0
    assert updated.current_data.total == 105.0
    assert updated.status == "approved"
    assert len(updated.review_events) == 1
    assert updated.review_events[0].before_data.total == 100.0
    assert updated.review_events[0].after_data.total == 105.0


def test_rereview_already_approved_or_rejected_invoice(tmp_path: Path) -> None:
    repo = InvoiceRepository(tmp_path / "invoices.db")
    repo.init_schema()
    rec = _record("1", "approved", "2026-11-26T10:00:00Z")
    repo.create_invoice(rec)
    updated = repo.update_after_review(
        "1",
        status="rejected",
        current_data=rec.current_data,
        confidences=rec.confidences,
        issues=[ValidationIssue(code="TOTAL_MATH_MISMATCH", field="total", severity="error", message="bad")],
        action="rejected",
        note="Duplicate vendor invoice",
    )
    assert updated.status == "rejected"
    assert len(updated.review_events) == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest projects/01-invoice-processor/backend/tests/test_db.py -v`
Expected: FAIL with `ModuleNotFoundError` for `invoice_processor.db`.

- [ ] **Step 3: Implement `db.py`**

Create `invoices` and `review_events` tables in SQLite with foreign keys enabled (`PRAGMA foreign_keys = ON`). Return `status_counts` containing keys `all`, `needs_review`, `auto_approved`, `approved`, `rejected`.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest projects/01-invoice-processor/backend/tests/test_db.py -v`
Expected: PASS (4 passed).

- [ ] **Step 5: Commit**

```bash
git add projects/01-invoice-processor/backend/
git commit -m "feat(invoice): add SQLite repository for invoices and review audit log"
```

---

### Task 7: Synthetic 16-invoice golden dataset generator, invoice eval suite, and CLI

Files:
- Create: `projects/01-invoice-processor/dataset/generate_dataset.py`
- Create: `projects/01-invoice-processor/backend/src/invoice_processor/eval_suite.py`
- Create: `projects/01-invoice-processor/backend/src/invoice_processor/cli.py`
- Test: `projects/01-invoice-processor/backend/tests/test_eval_suite.py`

Interfaces:
- Consumes: `eval_harness` (`EvalCase`, `PredictionOutput`, `ScorerResult`, `EvalRunReport`, `run_eval_suite`, `EvalStore`), `invoice_processor.ingest`, `invoice_processor.extractor`, `invoice_processor.validator`
- Produces (`generate_dataset.py`):
  - `generate_golden_dataset(output_dir: Path, seed: int = 42) -> Path` (writes `manifest.json`, 16 files in `files/`, 16 labels in `labels/`)
- Produces (`invoice_processor.eval_suite`):
  - `SUITE_NAME = "invoice-golden-v1"`
  - `load_golden_cases(dataset_dir: Path) -> list[EvalCase]`
  - `score_invoice_prediction(expected: dict[str, Any], predicted: dict[str, Any]) -> ScorerResult`
  - `run_invoice_eval(settings: Settings, *, model: str, prompt_version: str = "v1", mode: Literal["mock", "live"] = "mock", max_cost_usd: float | None = None) -> EvalRunReport`

- [ ] **Step 1: Write the failing test**

Create `projects/01-invoice-processor/backend/tests/test_eval_suite.py`:

```python
import importlib.util
import json
from pathlib import Path
import pytest

from invoice_processor.config import Settings
from invoice_processor.eval_suite import load_golden_cases, run_invoice_eval, score_invoice_prediction


def _load_generator():
    path = Path(__file__).resolve().parents[2] / "dataset" / "generate_dataset.py"
    spec = importlib.util.spec_from_file_location("generate_dataset", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_generate_dataset_creates_16_valid_invoices_and_labels(tmp_path: Path) -> None:
    gen = _load_generator()
    manifest_path = gen.generate_golden_dataset(tmp_path, seed=42)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert len(manifest["cases"]) == 16
    statuses = [c["expected_status"] for c in manifest["cases"]]
    assert statuses.count("auto_approved") == 14
    assert statuses.count("needs_review") == 2
    for c in manifest["cases"]:
        assert (tmp_path / c["file_path"]).exists()
        assert (tmp_path / c["label_path"]).exists()


def test_score_normalization_and_line_item_f1() -> None:
    expected = {
        "data": {
            "vendor_name": "Northwind   Logistics",
            "invoice_number": "#INV-100",
            "invoice_date": "2026-11-01",
            "due_date": None,
            "currency": "usd",
            "line_items": [{"description": "Cloud Hosting Plan", "quantity": 1, "unit_price": 100.0, "amount": 100.0}],
            "subtotal": 100.0,
            "tax": 0.0,
            "total": 100.0,
        },
        "expected_status": "auto_approved",
    }
    predicted = {
        "data": {
            "vendor_name": "northwind logistics",
            "invoice_number": "inv-100",
            "invoice_date": "2026-11-01",
            "due_date": None,
            "currency": "USD",
            "line_items": [{"description": "Cloud Hosting Plan", "quantity": 1, "unit_price": 100.0, "amount": 100.01}],
            "subtotal": 100.01,
            "tax": 0.0,
            "total": 100.01,
        },
        "predicted_status": "auto_approved",
    }
    res = score_invoice_prediction(expected, predicted)
    assert res.score == pytest.approx(1.0)
    assert res.passed is True


def test_pass_rule_requires_score_085_and_matching_routing() -> None:
    expected = {
        "data": {
            "vendor_name": "A", "invoice_number": "1", "invoice_date": "2026-01-01", "due_date": None,
            "currency": "USD", "line_items": [], "subtotal": 10.0, "tax": 0.0, "total": 10.0,
        },
        "expected_status": "needs_review",
    }
    predicted = {"data": expected["data"], "predicted_status": "auto_approved"}
    res = score_invoice_prediction(expected, predicted)
    assert res.score == pytest.approx(1.0)
    assert res.passed is False


def test_run_invoice_eval_mock_end_to_end_persists_to_sqlite(tmp_path: Path) -> None:
    gen = _load_generator()
    ds_dir = tmp_path / "dataset"
    gen.generate_golden_dataset(ds_dir, seed=42)
    settings = Settings(
        openrouter_api_key="",
        default_model="google/gemini-2.5-flash",
        db_path=tmp_path / "app.db",
        uploads_dir=tmp_path / "uploads",
        dataset_dir=ds_dir,
        prompts_dir=Path(__file__).resolve().parents[1] / "prompts",
        frontend_dist_dir=tmp_path / "dist",
        eval_max_cost_usd=0.25,
    )
    report = run_invoice_eval(settings, model="google/gemini-2.5-flash", mode="mock")
    assert report.summary.case_count == 16
    assert report.summary.total_cost_usd == 0.0
    assert report.summary.extra_metrics["routing_accuracy"] == pytest.approx(1.0)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest projects/01-invoice-processor/backend/tests/test_eval_suite.py -v`
Expected: FAIL because `generate_dataset.py` and `eval_suite.py` do not exist.

- [ ] **Step 3: Implement `generate_dataset.py`, `eval_suite.py`, and `cli.py`**

In `generate_dataset.py`: deterministically generate all 16 scenarios specified in the design doc (6 clean 1-page PDFs, 2 2-page PDFs, 3 tilted/noisy PNG/JPG scans, 1 zero-tax PDF, 1 EUR PDF, 1 missing `due_date` PDF, 1 math-mismatch PDF, and 1 obscured-invoice-number degraded scan with `invoice_number: null` in its label).
In `eval_suite.py`: implement exact field normalization, `0.01` monetary tolerance, `0.70` `SequenceMatcher` greedy line-item F1, `0.70 * top_level_avg + 0.30 * line_item_f1`, `passed = (score >= 0.85) and (predicted_status == expected_status)`, `routing_accuracy` in `extra_metrics`, and persistence via `EvalStore`.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest projects/01-invoice-processor/backend/tests/test_eval_suite.py -v`
Expected: PASS (4 passed).

- [ ] **Step 5: Commit**

```bash
git add projects/01-invoice-processor/dataset/generate_dataset.py projects/01-invoice-processor/backend/
git commit -m "feat(invoice): add 16-case golden dataset generator and eval suite"
```

---

### Task 8: FastAPI REST API and static frontend serving

Files:
- Create: `projects/01-invoice-processor/backend/src/invoice_processor/api.py`
- Test: `projects/01-invoice-processor/backend/tests/test_api.py`

Interfaces:
- Consumes: `config.py`, `models.py`, `ingest.py`, `validator.py`, `extractor.py`, `db.py`, `eval_suite.py`, `eval_harness`
- Produces (`invoice_processor.api`):
  - `create_app(settings: Settings | None = None, extractor_override: ExtractorProtocol | None = None) -> FastAPI`
  - `app: FastAPI` (module-level default app for `uvicorn invoice_processor.api:app`)

- [ ] **Step 1: Write the failing test**

Create `projects/01-invoice-processor/backend/tests/test_api.py`:

```python
import io
from pathlib import Path
import fitz
from fastapi.testclient import TestClient

from invoice_processor.api import create_app
from invoice_processor.config import Settings
from invoice_processor.extractor import MockExtractor


def _pdf_bytes(pages: int = 1) -> bytes:
    doc = fitz.open()
    for i in range(pages):
        p = doc.new_page()
        p.insert_text((72, 72), f"Test Invoice Page {i + 1}")
    return doc.tobytes()


def _client(tmp_path: Path) -> TestClient:
    settings = Settings(
        openrouter_api_key="sk-or-secret-never-leak",
        default_model="google/gemini-2.5-flash",
        db_path=tmp_path / "test.db",
        uploads_dir=tmp_path / "uploads",
        dataset_dir=tmp_path / "dataset",
        prompts_dir=Path(__file__).resolve().parents[1] / "prompts",
        frontend_dist_dir=tmp_path / "dist",
        eval_max_cost_usd=0.25,
    )
    return TestClient(create_app(settings=settings, extractor_override=MockExtractor()))


def test_health_and_models_do_not_leak_api_key(tmp_path: Path) -> None:
    client = _client(tmp_path)
    h = client.get("/api/health")
    m = client.get("/api/models")
    assert h.status_code == 200
    assert h.json()["openrouter_configured"] is True
    assert m.status_code == 200
    assert "sk-or-secret" not in h.text and "sk-or-secret" not in m.text


def test_upload_list_detail_and_page_image(tmp_path: Path) -> None:
    client = _client(tmp_path)
    up = client.post("/api/invoices/upload", files={"file": ("inv.pdf", _pdf_bytes(1), "application/pdf")})
    assert up.status_code == 200
    inv_id = up.json()["id"]

    lst = client.get("/api/invoices")
    assert lst.status_code == 200
    assert len(lst.json()["items"]) == 1

    det = client.get(f"/api/invoices/{inv_id}")
    assert det.status_code == 200

    pg = client.get(f"/api/invoices/{inv_id}/pages/1")
    assert pg.status_code == 200
    assert pg.headers["content-type"] == "image/png"


def test_upload_error_codes_400_and_413(tmp_path: Path) -> None:
    client = _client(tmp_path)
    bad = client.post("/api/invoices/upload", files={"file": ("bad.pdf", b"broken", "application/pdf")})
    assert bad.status_code == 400
    big = client.post("/api/invoices/upload", files={"file": ("big.pdf", b"x" * (10 * 1024 * 1024 + 1), "application/pdf")})
    assert big.status_code == 413


def test_validate_endpoint_does_not_mutate_db(tmp_path: Path) -> None:
    client = _client(tmp_path)
    inv = client.post("/api/invoices/upload", files={"file": ("inv.pdf", _pdf_bytes(), "application/pdf")}).json()
    edited = dict(inv["current_data"], total=9999.0)
    val = client.post(f"/api/invoices/{inv['id']}/validate", json=edited)
    assert val.status_code == 200
    assert val.json()["would_be_status"] == "needs_review"
    fetched = client.get(f"/api/invoices/{inv['id']}").json()
    assert fetched["current_data"]["total"] == inv["current_data"]["total"]


def test_review_strict_422_on_error_and_approve_after_fix(tmp_path: Path) -> None:
    client = _client(tmp_path)
    inv = client.post("/api/invoices/upload", files={"file": ("inv.pdf", _pdf_bytes(), "application/pdf")}).json()
    bad_data = dict(inv["current_data"], total=9999.0)
    resp_err = client.post(f"/api/invoices/{inv['id']}/review", json={"action": "approved", "data": bad_data})
    assert resp_err.status_code == 422

    resp_ok = client.post(
        f"/api/invoices/{inv['id']}/review",
        json={"action": "approved", "data": inv["current_data"], "note": "Verified"},
    )
    assert resp_ok.status_code == 200
    assert resp_ok.json()["status"] == "approved"


def test_review_save_draft_and_reject(tmp_path: Path) -> None:
    client = _client(tmp_path)
    inv = client.post("/api/invoices/upload", files={"file": ("inv.pdf", _pdf_bytes(), "application/pdf")}).json()
    draft = client.post(
        f"/api/invoices/{inv['id']}/review",
        json={"action": "edited", "data": inv["current_data"], "note": "WIP"},
    )
    assert draft.status_code == 200
    assert draft.json()["status"] == "needs_review"
    rej = client.post(
        f"/api/invoices/{inv['id']}/review",
        json={"action": "rejected", "data": inv["current_data"], "note": "Invalid"},
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "rejected"


def test_eval_run_list_detail_and_compare_endpoints(tmp_path: Path) -> None:
    import importlib.util
    ds_dir = tmp_path / "dataset"
    gen_path = Path(__file__).resolve().parents[2] / "dataset" / "generate_dataset.py"
    spec = importlib.util.spec_from_file_location("generate_dataset", gen_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    mod.generate_golden_dataset(ds_dir, seed=42)

    settings = Settings(
        openrouter_api_key="", default_model="google/gemini-2.5-flash",
        db_path=tmp_path / "eval.db", uploads_dir=tmp_path / "uploads",
        dataset_dir=ds_dir, prompts_dir=Path(__file__).resolve().parents[1] / "prompts",
        frontend_dist_dir=tmp_path / "dist", eval_max_cost_usd=0.25,
    )
    client = TestClient(create_app(settings=settings, extractor_override=MockExtractor(ds_dir)))
    r1 = client.post("/api/evals/runs", json={"mode": "mock", "model": "google/gemini-2.5-flash"}).json()
    r2 = client.post("/api/evals/runs", json={"mode": "mock", "model": "openai/gpt-4o-mini"}).json()
    runs = client.get("/api/evals/runs").json()
    assert len(runs) == 2
    detail = client.get(f"/api/evals/runs/{r1['summary']['run_id']}").json()
    assert detail["summary"]["case_count"] == 16
    cmp = client.get(f"/api/evals/compare?baseline_run_id={r1['summary']['run_id']}&candidate_run_id={r2['summary']['run_id']}").json()
    assert "markdown_report" in cmp
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest projects/01-invoice-processor/backend/tests/test_api.py -v`
Expected: FAIL with `ModuleNotFoundError` for `invoice_processor.api`.

- [ ] **Step 3: Implement `api.py`**

Wire all 12 endpoints from the spec, map `IngestionError` to its HTTP status code, map `ExtractionError` to HTTP 502, enforce the strict HTTP 422 gate on `action == "approved"` with error issues, configure local CORS for Vite (`http://localhost:5173`), and mount SPA fallback when `frontend_dist_dir / "index.html"` exists.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest projects/01-invoice-processor/backend/tests/test_api.py -v`
Expected: PASS (7 passed).

- [ ] **Step 5: Commit**

```bash
git add projects/01-invoice-processor/backend/
git commit -m "feat(invoice): implement FastAPI REST endpoints and static SPA fallback"
```

---

### Task 9: React + Vite + TypeScript frontend

Files:
- Create: `projects/01-invoice-processor/frontend/package.json`
- Create: `projects/01-invoice-processor/frontend/tsconfig.json`
- Create: `projects/01-invoice-processor/frontend/vite.config.ts`
- Create: `projects/01-invoice-processor/frontend/index.html`
- Create: `projects/01-invoice-processor/frontend/src/main.tsx`
- Create: `projects/01-invoice-processor/frontend/src/styles.css`
- Create: `projects/01-invoice-processor/frontend/src/types.ts`
- Create: `projects/01-invoice-processor/frontend/src/api.ts`
- Create: `projects/01-invoice-processor/frontend/src/App.tsx`
- Create: `projects/01-invoice-processor/frontend/src/components/UploadView.tsx`
- Create: `projects/01-invoice-processor/frontend/src/components/ReviewQueueView.tsx`
- Create: `projects/01-invoice-processor/frontend/src/components/EvalDashboardView.tsx`
- Test: `projects/01-invoice-processor/frontend/src/__tests__/App.test.tsx`

Interfaces:
- Consumes FastAPI REST contract (`/api/health`, `/api/models`, `/api/invoices/*`, `/api/evals/*`)
- Vite dev proxy forwards `/api` to `http://127.0.0.1:8000`

- [ ] **Step 1: Scaffold `package.json`, `tsconfig.json`, `vite.config.ts`, `index.html`, and install dependencies**

Install `react`, `react-dom`, `lucide-react`, plus dev dependencies `vite`, `@vitejs/plugin-react`, `typescript`, `vitest`, `@testing-library/react`, `@testing-library/jest-dom`, `@testing-library/user-event`, `jsdom` using `npm.cmd install`.

- [ ] **Step 2: Write the failing frontend tests**

Create `projects/01-invoice-processor/frontend/src/__tests__/App.test.tsx` with mocked `globalThis.fetch` covering:
1. `renders navigation tabs and uploads an invoice` (submits file via `UploadView` and renders extracted result + jump-to-review button).
2. `disables Approve when error validation issues remain and enables after fix` (loads a `needs_review` invoice with `TOTAL_MATH_MISMATCH`, verifies Approve button is disabled with inline message, edits `total` so `/validate` returns no errors, verifies Approve enables).
3. `renders eval dashboard KPIs and baseline vs candidate comparison diff` (switches to Eval Dashboard, verifies run list, KPI cards, and comparison diff table).

- [ ] **Step 3: Run frontend test to verify it fails**

Run: `npm.cmd test -- --run` (inside `projects/01-invoice-processor/frontend/`)
Expected: FAIL because React components do not exist yet.

- [ ] **Step 4: Implement `types.ts`, `api.ts`, `styles.css`, `App.tsx`, and the three views**

Follow the financial-operations aesthetic from the spec: light neutral palette, crisp hairline borders, tabular monospace numerals for amounts/tokens/latencies, high-contrast status pills, zero purple AI gradients. Ensure `ReviewQueueView` includes status filter pills with counts, split-pane document viewer (page prev/next, Fit/100%/150% zoom), editable top-level fields and dynamic line-item rows, live `/validate` calls on edit, `Save Draft`, `Approve` (disabled when any `error` issue exists, with explanation), `Reject`, reviewer note input, and collapsible `review_events` audit timeline.

- [ ] **Step 5: Run frontend tests and production build**

Run: `npm.cmd test -- --run && npm.cmd run build` (inside `projects/01-invoice-processor/frontend/`)
Expected: PASS (3 tests passed) and `dist/` built cleanly with zero TypeScript errors.

- [ ] **Step 6: Commit**

```bash
git add projects/01-invoice-processor/frontend/
git commit -m "feat(invoice-ui): build React upload, split-pane review queue, and eval dashboard"
```

---

### Task 10: Generate committed golden dataset, run live OpenRouter benchmark, and write READMEs

Files:
- Create (generated): `projects/01-invoice-processor/dataset/manifest.json`
- Create (generated): `projects/01-invoice-processor/dataset/files/*` (16 invoices)
- Create (generated): `projects/01-invoice-processor/dataset/labels/*` (16 labels)
- Create: `README.md`
- Create: `projects/01-invoice-processor/README.md`

- [ ] **Step 1: Generate the 16-case golden dataset in `projects/01-invoice-processor/dataset/`**

Run: `uv run python projects/01-invoice-processor/dataset/generate_dataset.py`
Expected: `manifest.json`, 16 invoice files, and 16 label JSONs created deterministically.

- [ ] **Step 2: Run full automated test suites (zero live cost)**

Run: `uv run pytest -v` (repo root) and `npm.cmd test -- --run && npm.cmd run build` (frontend directory).
Expected: All Python and Vitest tests pass, Vite build succeeds.

- [ ] **Step 3: Run live OpenRouter benchmark with strict cost cap**

Run:
- `uv run python -m invoice_processor.cli eval --mode live --model google/gemini-2.5-flash --max-cost-usd 0.25`
- `uv run python -m invoice_processor.cli eval --mode live --model openai/gpt-4o-mini --max-cost-usd 0.25`
- `uv run python -m invoice_processor.cli compare --latest 2`
Record the real measured accuracy, routing accuracy, p50/p95 latency, token counts, and USD cost in `projects/01-invoice-processor/README.md` and root `README.md`.

- [ ] **Step 4: Verify FastAPI serving built SPA and `/api/health`**

Start `uvicorn invoice_processor.api:app` briefly against local port, curl `/api/health` and `/` (`index.html`), confirm HTTP 200 and zero leaked secrets, then stop the temporary server.

- [ ] **Step 5: Commit dataset and documentation**

```bash
git status --short --ignored   # verify .env and data/ remain ignored
git add README.md projects/01-invoice-processor/README.md projects/01-invoice-processor/dataset/
git commit -m "docs(invoice): add golden dataset, live OpenRouter benchmarks, and READMEs"
```
