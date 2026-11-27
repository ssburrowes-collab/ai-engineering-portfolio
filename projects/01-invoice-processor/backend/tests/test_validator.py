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
    assert any(
        i.code == "INVALID_DATE_FORMAT" and i.field == "invoice_date" for i in issues1
    )

    reversed_dates = _valid_invoice().model_copy(update={"due_date": "2026-10-15"})
    issues2, _ = validate_invoice(reversed_dates, _high_conf())
    assert any(
        i.code == "DUE_BEFORE_INVOICE_DATE" and i.field == "due_date" for i in issues2
    )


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
        update={
            "line_items": [
                LineItem(description="A", quantity=3.0, unit_price=10.0, amount=31.0)
            ],
            "subtotal": 31.0,
            "tax": 0.0,
            "total": 31.0,
        }
    )
    issues_line, _ = validate_invoice(line_fail, _high_conf())
    assert any(
        i.code == "LINE_ITEM_MATH_MISMATCH" and i.field == "line_items[0]"
        for i in issues_line
    )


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


def test_rejects_non_hyphenated_iso_dates() -> None:
    for bad_date in ("20261101", "2026-W44-1"):
        inv = _valid_invoice().model_copy(update={"invoice_date": bad_date})
        issues, status = validate_invoice(inv, _high_conf())
        assert any(
            i.code == "INVALID_DATE_FORMAT" and i.field == "invoice_date"
            for i in issues
        )
        assert status == "needs_review"


def test_tax_rate_only_invoice_validates_total_math() -> None:
    zylker = InvoiceData(
        vendor_name="Zylker Thread & Weave",
        invoice_number="INV-000002",
        invoice_date="2023-05-18",
        due_date="2023-05-18",
        currency="USD",
        line_items=[
            LineItem(description="Pepe Jeans", quantity=1.0, unit_price=24.99, amount=24.99),
            LineItem(description="Boys Shirt", quantity=1.0, unit_price=16.99, amount=16.99),
            LineItem(description="Men Shirt", quantity=1.0, unit_price=19.99, amount=19.99),
        ],
        subtotal=61.97,
        tax=None,
        tax_rate=5.0,
        total=65.06,
    )
    issues, status = validate_invoice(zylker, _high_conf())
    assert issues == []
    assert status == "auto_approved"


def test_tax_rate_only_mismatch_and_invalid_range() -> None:
    bad_total = InvoiceData(
        vendor_name="Zylker Thread & Weave",
        invoice_number="INV-000002",
        invoice_date="2023-05-18",
        due_date="2023-05-18",
        currency="USD",
        line_items=[],
        subtotal=61.97,
        tax=None,
        tax_rate=5.0,
        total=70.00,
    )
    issues_tot, status_tot = validate_invoice(bad_total, _high_conf())
    assert any(i.code == "TOTAL_MATH_MISMATCH" for i in issues_tot)
    assert status_tot == "needs_review"

    for bad_rate in (-1.0, 105.0):
        bad_range = bad_total.model_copy(update={"tax_rate": bad_rate, "total": 61.97})
        issues_rng, _ = validate_invoice(bad_range, _high_conf())
        assert any(i.code == "INVALID_TAX_RATE" and i.field == "tax_rate" for i in issues_rng)

    both_mismatch = _valid_invoice().model_copy(update={"tax": 10.0, "tax_rate": 5.0, "total": 135.0})
    issues_both, _ = validate_invoice(both_mismatch, _high_conf())
    assert any(i.code == "TAX_RATE_MATH_MISMATCH" and i.field == "tax" for i in issues_both)

    low_rate_conf = _high_conf().model_copy(update={"tax_rate": 0.60})
    zylker_ok = bad_total.model_copy(update={"total": 65.06})
    issues_lc, status_lc = validate_invoice(zylker_ok, low_rate_conf)
    assert any(i.code == "LOW_CONFIDENCE" and i.field == "tax_rate" for i in issues_lc)
    assert status_lc == "needs_review"
