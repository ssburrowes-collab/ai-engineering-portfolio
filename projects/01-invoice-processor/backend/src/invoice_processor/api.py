"""FastAPI REST API and static SPA host for the invoice processor."""

from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any
import uuid

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from eval_harness import EvalComparison, EvalRunReport, EvalRunSummary, EvalStore, compare_runs

from invoice_processor.config import Settings, load_settings
from invoice_processor.db import InvoiceRepository
from invoice_processor.eval_suite import run_invoice_eval
from invoice_processor.extractor import (
    SUPPORTED_MODELS,
    ExtractionError,
    ExtractorProtocol,
    MockExtractor,
    OpenRouterExtractor,
)
from invoice_processor.ingest import (
    IngestionError,
    ingest_invoice_bytes,
    save_rendered_pages,
)
from invoice_processor.models import (
    InvoiceData,
    InvoiceRecord,
    ReviewRequest,
    RunEvalRequest,
    ValidateResponse,
)
from invoice_processor.validator import (
    all_verified_confidences,
    apply_human_edit_confidences,
    has_error_issues,
    validate_invoice,
)


def create_app(
    settings: Settings | None = None,
    extractor_override: ExtractorProtocol | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = settings or load_settings()
    repo = InvoiceRepository(cfg.db_path)
    eval_store = EvalStore(cfg.db_path)
    repo.init_schema()
    eval_store.init_schema()

    app = FastAPI(title="AI Invoice Processor", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def _get_extractor() -> ExtractorProtocol:
        if extractor_override is not None:
            return extractor_override
        if cfg.openrouter_api_key:
            return OpenRouterExtractor(
                api_key=cfg.openrouter_api_key,
                prompts_dir=cfg.prompts_dir,
            )
        return MockExtractor(dataset_dir=cfg.dataset_dir)

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "openrouter_configured": bool(cfg.openrouter_api_key),
        }

    @app.get("/api/models")
    def list_models() -> dict[str, Any]:
        return {
            "default_model": cfg.default_model,
            "models": [m.model_dump() for m in SUPPORTED_MODELS],
        }

    @app.post("/api/invoices/upload", response_model=InvoiceRecord)
    def upload_invoice(
        file: UploadFile = File(...),
        model: str | None = Form(None),
    ) -> InvoiceRecord:
        filename = file.filename or "invoice.bin"
        content = file.file.read()
        try:
            ingested = ingest_invoice_bytes(filename, content, file.content_type)
        except IngestionError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

        chosen_model = (model or cfg.default_model).strip()
        extractor = _get_extractor()
        try:
            extraction = extractor.extract(
                ingested.page_png_bytes,
                model=chosen_model,
                prompt_version="v1",
                filename=filename,
            )
        except ExtractionError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        invoice_id = uuid.uuid4().hex[:12]
        save_rendered_pages(
            cfg.uploads_dir,
            invoice_id,
            filename,
            content,
            ingested.page_png_bytes,
        )
        now = datetime.now(timezone.utc).isoformat()
        record = InvoiceRecord(
            id=invoice_id,
            filename=ingested.filename,
            mime_type=ingested.mime_type,
            page_count=ingested.page_count,
            status=extraction.status,
            extracted_data=extraction.data,
            current_data=extraction.data,
            confidences=extraction.confidences,
            issues=extraction.issues,
            model=extraction.model,
            prompt_version=extraction.prompt_version,
            latency_ms=extraction.latency_ms,
            prompt_tokens=extraction.prompt_tokens,
            completion_tokens=extraction.completion_tokens,
            cost_usd=extraction.cost_usd,
            created_at=now,
            updated_at=now,
            review_events=[],
        )
        return repo.create_invoice(record)

    @app.get("/api/invoices")
    def list_invoices(status: str | None = Query(None)) -> dict[str, Any]:
        items, counts = repo.list_invoices(status=status)
        return {
            "items": [item.model_dump() for item in items],
            "counts": counts,
        }

    @app.get("/api/invoices/{invoice_id}", response_model=InvoiceRecord)
    def get_invoice(invoice_id: str) -> InvoiceRecord:
        record = repo.get_invoice(invoice_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Invoice not found.")
        return record

    @app.get("/api/invoices/{invoice_id}/pages/{page_num}")
    def get_invoice_page(invoice_id: str, page_num: int) -> FileResponse:
        if page_num < 1:
            raise HTTPException(status_code=404, detail="Page not found.")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", invoice_id):
            raise HTTPException(status_code=400, detail="Invalid invoice ID.")
        uploads_root = cfg.uploads_dir.resolve()
        page_path = (uploads_root / invoice_id / f"page_{page_num}.png").resolve()
        if not page_path.is_relative_to(uploads_root):
            raise HTTPException(status_code=400, detail="Invalid invoice ID.")
        if not page_path.exists():
            raise HTTPException(status_code=404, detail="Rendered page not found.")
        return FileResponse(page_path, media_type="image/png")

    @app.post("/api/invoices/{invoice_id}/validate", response_model=ValidateResponse)
    def validate_invoice_edits(
        invoice_id: str, data: InvoiceData
    ) -> ValidateResponse:
        record = repo.get_invoice(invoice_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Invoice not found.")
        effective_conf = apply_human_edit_confidences(
            record.extracted_data, data, record.confidences
        )
        issues, would_be_status = validate_invoice(data, effective_conf)
        return ValidateResponse(
            issues=issues,
            confidences=effective_conf,
            would_be_status=would_be_status,
            has_errors=has_error_issues(issues),
        )

    @app.post("/api/invoices/{invoice_id}/review", response_model=InvoiceRecord)
    def submit_review(invoice_id: str, body: ReviewRequest) -> InvoiceRecord:
        record = repo.get_invoice(invoice_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Invoice not found.")

        effective_conf = apply_human_edit_confidences(
            record.extracted_data, body.data, record.confidences
        )
        issues, _ = validate_invoice(body.data, effective_conf)

        if body.action == "approved":
            if has_error_issues(issues):
                raise HTTPException(
                    status_code=422,
                    detail={
                        "message": "Cannot approve invoice while error-severity validation issues remain.",
                        "issues": [i.model_dump() for i in issues],
                    },
                )
            effective_conf = all_verified_confidences()
            issues, _ = validate_invoice(body.data, effective_conf)
            new_status = "approved"
        elif body.action == "rejected":
            new_status = "rejected"
        else:
            new_status = "needs_review"

        return repo.update_after_review(
            invoice_id,
            status=new_status,
            current_data=body.data,
            confidences=effective_conf,
            issues=issues,
            action=body.action,
            note=body.note,
        )

    @app.get("/api/evals/runs", response_model=list[EvalRunSummary])
    def list_eval_runs() -> list[EvalRunSummary]:
        return eval_store.list_runs()

    @app.get("/api/evals/runs/{run_id}", response_model=EvalRunReport)
    def get_eval_run(run_id: str) -> EvalRunReport:
        report = eval_store.get_run(run_id)
        if report is None:
            raise HTTPException(status_code=404, detail="Eval run not found.")
        return report

    @app.post("/api/evals/runs", response_model=EvalRunReport)
    def trigger_eval_run(body: RunEvalRequest) -> EvalRunReport:
        chosen_model = (body.model or cfg.default_model).strip()
        if body.mode == "live" and not cfg.openrouter_api_key and extractor_override is None:
            raise HTTPException(
                status_code=400,
                detail="OPENROUTER_API_KEY is required for live evaluation runs.",
            )
        try:
            return run_invoice_eval(
                cfg,
                model=chosen_model,
                prompt_version=body.prompt_version,
                mode=body.mode,
                max_cost_usd=body.max_cost_usd,
                extractor_override=extractor_override,
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/evals/compare", response_model=EvalComparison)
    def compare_eval_runs(
        baseline_run_id: str = Query(...),
        candidate_run_id: str = Query(...),
    ) -> EvalComparison:
        base = eval_store.get_run(baseline_run_id)
        cand = eval_store.get_run(candidate_run_id)
        if base is None or cand is None:
            raise HTTPException(status_code=404, detail="Baseline or candidate run not found.")
        return compare_runs(base, cand)

    dist_dir = cfg.frontend_dist_dir
    index_html = dist_dir / "index.html"
    if index_html.exists():
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str) -> FileResponse:
            if full_path.startswith("api"):
                raise HTTPException(status_code=404, detail="Not found.")
            candidate = (dist_dir / full_path).resolve()
            if (
                full_path
                and candidate.is_file()
                and candidate.is_relative_to(dist_dir.resolve())
            ):
                return FileResponse(candidate)
            return FileResponse(index_html)

    return app


app = create_app()
