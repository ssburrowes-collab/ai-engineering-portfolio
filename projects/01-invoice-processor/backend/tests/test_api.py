import importlib.util
from pathlib import Path
from fastapi.testclient import TestClient
import pymupdf

from invoice_processor.api import create_app
from invoice_processor.config import Settings
from invoice_processor.extractor import MockExtractor


def _pdf_bytes(pages: int = 1) -> bytes:
    doc = pymupdf.open()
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
    up = client.post(
        "/api/invoices/upload",
        files={"file": ("inv.pdf", _pdf_bytes(1), "application/pdf")},
    )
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
    bad = client.post(
        "/api/invoices/upload",
        files={"file": ("bad.pdf", b"broken", "application/pdf")},
    )
    assert bad.status_code == 400
    big = client.post(
        "/api/invoices/upload",
        files={"file": ("big.pdf", b"x" * (10 * 1024 * 1024 + 1), "application/pdf")},
    )
    assert big.status_code == 413


def test_validate_endpoint_does_not_mutate_db(tmp_path: Path) -> None:
    client = _client(tmp_path)
    inv = client.post(
        "/api/invoices/upload",
        files={"file": ("inv.pdf", _pdf_bytes(), "application/pdf")},
    ).json()
    edited = dict(inv["current_data"], total=9999.0)
    val = client.post(f"/api/invoices/{inv['id']}/validate", json=edited)
    assert val.status_code == 200
    assert val.json()["would_be_status"] == "needs_review"
    fetched = client.get(f"/api/invoices/{inv['id']}").json()
    assert fetched["current_data"]["total"] == inv["current_data"]["total"]


def test_review_strict_422_on_error_and_approve_after_fix(tmp_path: Path) -> None:
    client = _client(tmp_path)
    inv = client.post(
        "/api/invoices/upload",
        files={"file": ("inv.pdf", _pdf_bytes(), "application/pdf")},
    ).json()
    bad_data = dict(inv["current_data"], total=9999.0)
    resp_err = client.post(
        f"/api/invoices/{inv['id']}/review",
        json={"action": "approved", "data": bad_data},
    )
    assert resp_err.status_code == 422

    resp_ok = client.post(
        f"/api/invoices/{inv['id']}/review",
        json={"action": "approved", "data": inv["current_data"], "note": "Verified"},
    )
    assert resp_ok.status_code == 200
    assert resp_ok.json()["status"] == "approved"


def test_review_save_draft_and_reject(tmp_path: Path) -> None:
    client = _client(tmp_path)
    inv = client.post(
        "/api/invoices/upload",
        files={"file": ("inv.pdf", _pdf_bytes(), "application/pdf")},
    ).json()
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
    ds_dir = tmp_path / "dataset"
    gen_path = Path(__file__).resolve().parents[2] / "dataset" / "generate_dataset.py"
    spec = importlib.util.spec_from_file_location("generate_dataset", gen_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    mod.generate_golden_dataset(ds_dir, seed=42)

    settings = Settings(
        openrouter_api_key="",
        default_model="google/gemini-2.5-flash",
        db_path=tmp_path / "eval.db",
        uploads_dir=tmp_path / "uploads",
        dataset_dir=ds_dir,
        prompts_dir=Path(__file__).resolve().parents[1] / "prompts",
        frontend_dist_dir=tmp_path / "dist",
        eval_max_cost_usd=0.25,
    )
    client = TestClient(
        create_app(settings=settings, extractor_override=MockExtractor(ds_dir))
    )
    r1 = client.post(
        "/api/evals/runs",
        json={"mode": "mock", "model": "google/gemini-2.5-flash"},
    ).json()
    r2 = client.post(
        "/api/evals/runs",
        json={"mode": "mock", "model": "openai/gpt-4o-mini"},
    ).json()
    runs = client.get("/api/evals/runs").json()
    assert len(runs) == 2
    detail = client.get(f"/api/evals/runs/{r1['summary']['run_id']}").json()
    assert detail["summary"]["case_count"] == 17
    cmp = client.get(
        f"/api/evals/compare?baseline_run_id={r1['summary']['run_id']}&candidate_run_id={r2['summary']['run_id']}"
    ).json()
    assert "markdown_report" in cmp


def test_page_rejects_dotdot_invoice_id_and_upload_is_nonblocking(tmp_path: Path) -> None:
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
    (tmp_path / "page_1.png").write_bytes(b"outside-uploads")
    app = create_app(settings=settings, extractor_override=MockExtractor())
    client = TestClient(app)
    res = client.get("/api/invoices/%2E%2E/pages/1")
    assert res.status_code == 400

    # Verify upload handler is a sync endpoint (run in FastAPI threadpool, not blocking event loop)
    upload_route = next(r for r in app.routes if getattr(r, "path", None) == "/api/invoices/upload")
    import inspect
    assert not inspect.iscoroutinefunction(upload_route.endpoint)


def test_approve_allowed_with_warning_only_low_confidence(tmp_path: Path) -> None:
    from invoice_processor.models import ExtractionResult, FieldConfidences, InvoiceData, ValidationIssue

    class LowConfExtractor:
        def extract(self, page_png_bytes, *, model, prompt_version="v1", filename=""):
            data = InvoiceData(
                vendor_name="Acme", invoice_number="A-1", invoice_date="2026-11-01",
                due_date="2026-12-01", currency="USD", line_items=[],
                subtotal=100.0, tax=0.0, total=100.0,
            )
            conf = FieldConfidences(
                vendor_name=0.95, invoice_number=0.70, invoice_date=0.95,
                due_date=0.95, currency=0.95, subtotal=0.95, tax=0.95,
                total=0.95, line_items=0.95,
            )
            issues = [ValidationIssue(code="LOW_CONFIDENCE", field="invoice_number", severity="warning", message="low")]
            return ExtractionResult(
                data=data, confidences=conf, issues=issues, status="needs_review",
                model=model, prompt_version=prompt_version, latency_ms=5,
                prompt_tokens=0, completion_tokens=0, cost_usd=0.0,
            )

    settings = Settings(
        openrouter_api_key="", default_model="google/gemini-2.5-flash",
        db_path=tmp_path / "warn.db", uploads_dir=tmp_path / "uploads",
        dataset_dir=tmp_path / "dataset", prompts_dir=Path(__file__).resolve().parents[1] / "prompts",
        frontend_dist_dir=tmp_path / "dist", eval_max_cost_usd=0.25,
    )
    client = TestClient(create_app(settings=settings, extractor_override=LowConfExtractor()))
    inv = client.post("/api/invoices/upload", files={"file": ("w.pdf", _pdf_bytes(), "application/pdf")}).json()
    assert inv["status"] == "needs_review"

    approved = client.post(
        f"/api/invoices/{inv['id']}/review",
        json={"action": "approved", "data": inv["current_data"], "note": "Looks right"},
    )
    assert approved.status_code == 200
    body = approved.json()
    assert body["status"] == "approved"
    assert body["issues"] == []
    assert body["confidences"]["invoice_number"] == 1.0


def test_spa_static_fallback_serves_index_html(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    (dist_dir / "assets").mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>SPA_ROOT</body></html>", encoding="utf-8")
    (dist_dir / "assets" / "app.js").write_text("console.log('ok');", encoding="utf-8")

    settings = Settings(
        openrouter_api_key="", default_model="google/gemini-2.5-flash",
        db_path=tmp_path / "spa.db", uploads_dir=tmp_path / "uploads",
        dataset_dir=tmp_path / "dataset", prompts_dir=Path(__file__).resolve().parents[1] / "prompts",
        frontend_dist_dir=dist_dir, eval_max_cost_usd=0.25,
    )
    client = TestClient(create_app(settings=settings, extractor_override=MockExtractor()))
    assert "SPA_ROOT" in client.get("/").text
    assert "SPA_ROOT" in client.get("/review").text
    assert "console.log('ok')" in client.get("/assets/app.js").text
    assert client.get("/api/nonexistent").status_code == 404
