from pathlib import Path

from invoice_processor.db import InvoiceRepository
from invoice_processor.models import (
    FieldConfidences,
    InvoiceData,
    InvoiceRecord,
    ValidationIssue,
)


def _record(inv_id: str, status: str, created_at: str) -> InvoiceRecord:
    data = InvoiceData(
        vendor_name="Vendor A",
        invoice_number=f"INV-{inv_id}",
        invoice_date="2026-11-01",
        due_date="2026-12-01",
        currency="USD",
        line_items=[],
        subtotal=100.0,
        tax=0.0,
        total=100.0,
    )
    conf = FieldConfidences(
        vendor_name=0.95,
        invoice_number=0.95,
        invoice_date=0.95,
        due_date=0.95,
        currency=0.95,
        subtotal=0.95,
        tax=0.95,
        total=0.95,
        line_items=0.95,
    )
    return InvoiceRecord(
        id=inv_id,
        filename=f"{inv_id}.pdf",
        mime_type="application/pdf",
        page_count=1,
        status=status,
        extracted_data=data,
        current_data=data,
        confidences=conf,
        issues=[],
        model="google/gemini-2.5-flash",
        prompt_version="v1",
        latency_ms=120,
        prompt_tokens=50,
        completion_tokens=20,
        cost_usd=0.001,
        created_at=created_at,
        updated_at=created_at,
        review_events=[],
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
        issues=[
            ValidationIssue(
                code="TOTAL_MATH_MISMATCH",
                field="total",
                severity="error",
                message="bad",
            )
        ],
        action="rejected",
        note="Duplicate vendor invoice",
    )
    assert updated.status == "rejected"
    assert len(updated.review_events) == 1
