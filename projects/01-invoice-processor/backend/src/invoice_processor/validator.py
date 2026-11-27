"""Deterministic business-rule and confidence validation for extracted invoices."""

from datetime import date
import re
from typing import Literal

from invoice_processor.models import FieldConfidences, InvoiceData, ValidationIssue

CONFIDENCE_THRESHOLD = 0.85
MATH_TOLERANCE = 0.02

_REQUIRED_TEXT_FIELDS = ("vendor_name", "invoice_number", "invoice_date")
_CONFIDENCE_CHECKED_FIELDS = (
    "vendor_name",
    "invoice_number",
    "invoice_date",
    "subtotal",
    "tax",
    "tax_rate",
    "total",
)


def _parse_iso_date(raw: str | None) -> date | None:
    if raw is None or not raw.strip():
        return None
    cleaned = raw.strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned):
        return None
    try:
        return date.fromisoformat(cleaned)
    except ValueError:
        return None


def has_error_issues(issues: list[ValidationIssue]) -> bool:
    """Return True if any issue has error severity."""
    return any(issue.severity == "error" for issue in issues)


def all_verified_confidences() -> FieldConfidences:
    """Return a FieldConfidences instance with all fields marked human-verified (1.0)."""
    return FieldConfidences(
        vendor_name=1.0,
        invoice_number=1.0,
        invoice_date=1.0,
        due_date=1.0,
        currency=1.0,
        subtotal=1.0,
        tax=1.0,
        tax_rate=1.0,
        total=1.0,
        line_items=1.0,
    )


def apply_human_edit_confidences(
    extracted: InvoiceData, edited: InvoiceData, confidences: FieldConfidences
) -> FieldConfidences:
    """Promote confidence to 1.0 for any field modified by a human reviewer."""
    updates: dict[str, float] = {}
    for field_name in (
        "vendor_name",
        "invoice_number",
        "invoice_date",
        "due_date",
        "currency",
        "subtotal",
        "tax",
        "tax_rate",
        "total",
        "line_items",
    ):
        if getattr(edited, field_name) != getattr(extracted, field_name):
            updates[field_name] = 1.0
    if not updates:
        return confidences
    return confidences.model_copy(update=updates)


def validate_invoice(
    data: InvoiceData, confidences: FieldConfidences
) -> tuple[list[ValidationIssue], Literal["auto_approved", "needs_review"]]:
    """Run deterministic schema, date, math, and confidence checks."""
    issues: list[ValidationIssue] = []

    for field_name in _REQUIRED_TEXT_FIELDS:
        val = getattr(data, field_name)
        if val is None or not str(val).strip():
            issues.append(
                ValidationIssue(
                    code="REQUIRED_FIELD_MISSING",
                    field=field_name,
                    severity="error",
                    message=f"Required field '{field_name}' is missing or empty.",
                )
            )

    if data.total is None:
        issues.append(
            ValidationIssue(
                code="REQUIRED_FIELD_MISSING",
                field="total",
                severity="error",
                message="Required field 'total' is missing.",
            )
        )

    parsed_invoice_date: date | None = None
    if data.invoice_date and data.invoice_date.strip():
        parsed_invoice_date = _parse_iso_date(data.invoice_date)
        if parsed_invoice_date is None:
            issues.append(
                ValidationIssue(
                    code="INVALID_DATE_FORMAT",
                    field="invoice_date",
                    severity="error",
                    message=f"Invalid invoice_date '{data.invoice_date}'; expected YYYY-MM-DD.",
                )
            )

    parsed_due_date: date | None = None
    if data.due_date is not None and data.due_date.strip():
        parsed_due_date = _parse_iso_date(data.due_date)
        if parsed_due_date is None:
            issues.append(
                ValidationIssue(
                    code="INVALID_DATE_FORMAT",
                    field="due_date",
                    severity="error",
                    message=f"Invalid due_date '{data.due_date}'; expected YYYY-MM-DD.",
                )
            )

    if (
        parsed_invoice_date is not None
        and parsed_due_date is not None
        and parsed_due_date < parsed_invoice_date
    ):
        issues.append(
            ValidationIssue(
                code="DUE_BEFORE_INVOICE_DATE",
                field="due_date",
                severity="error",
                message="Due date precedes invoice date.",
            )
        )

    for idx, item in enumerate(data.line_items):
        if item.quantity is not None and item.unit_price is not None:
            expected_amt = round(item.quantity * item.unit_price, 2)
            diff = round(abs(expected_amt - item.amount), 6)
            if diff > MATH_TOLERANCE:
                issues.append(
                    ValidationIssue(
                        code="LINE_ITEM_MATH_MISMATCH",
                        field=f"line_items[{idx}]",
                        severity="error",
                        message=(
                            f"Line item {idx + 1}: {item.quantity} x {item.unit_price:.2f} = "
                            f"{expected_amt:.2f}, but extracted amount is {item.amount:.2f}."
                        ),
                    )
                )

    if data.line_items and data.subtotal is not None:
        items_sum = round(sum(item.amount for item in data.line_items), 2)
        diff = round(abs(items_sum - data.subtotal), 6)
        if diff > MATH_TOLERANCE:
            issues.append(
                ValidationIssue(
                    code="SUBTOTAL_MATH_MISMATCH",
                    field="subtotal",
                    severity="error",
                    message=(
                        f"Line items sum to {items_sum:.2f}, "
                        f"which differs from subtotal {data.subtotal:.2f}."
                    ),
                )
            )

    valid_tax_rate = data.tax_rate is not None and 0.0 <= data.tax_rate <= 100.0
    if data.tax_rate is not None and not valid_tax_rate:
        issues.append(
            ValidationIssue(
                code="INVALID_TAX_RATE",
                field="tax_rate",
                severity="error",
                message=f"Tax rate {data.tax_rate}% must be between 0 and 100.",
            )
        )

    if data.subtotal is not None and data.tax is not None and valid_tax_rate:
        assert data.tax_rate is not None
        expected_tax = round(data.subtotal * (data.tax_rate / 100.0), 2)
        tax_diff = round(abs(expected_tax - data.tax), 6)
        if tax_diff > MATH_TOLERANCE:
            issues.append(
                ValidationIssue(
                    code="TAX_RATE_MATH_MISMATCH",
                    field="tax",
                    severity="error",
                    message=(
                        f"Subtotal ({data.subtotal:.2f}) x {data.tax_rate:.2f}% = "
                        f"{expected_tax:.2f}, which differs from tax {data.tax:.2f}."
                    ),
                )
            )

    if data.subtotal is not None and data.total is not None:
        if data.tax is not None:
            expected_total = round(data.subtotal + data.tax, 2)
            diff = round(abs(expected_total - data.total), 6)
            if diff > MATH_TOLERANCE:
                issues.append(
                    ValidationIssue(
                        code="TOTAL_MATH_MISMATCH",
                        field="total",
                        severity="error",
                        message=(
                            f"Subtotal ({data.subtotal:.2f}) + tax ({data.tax:.2f}) = "
                            f"{expected_total:.2f}, which differs from total {data.total:.2f}."
                        ),
                    )
                )
        elif valid_tax_rate:
            assert data.tax_rate is not None
            computed_tax = round(data.subtotal * (data.tax_rate / 100.0), 2)
            expected_total = round(data.subtotal + computed_tax, 2)
            diff = round(abs(expected_total - data.total), 6)
            if diff > MATH_TOLERANCE:
                issues.append(
                    ValidationIssue(
                        code="TOTAL_MATH_MISMATCH",
                        field="total",
                        severity="error",
                        message=(
                            f"Subtotal ({data.subtotal:.2f}) + {data.tax_rate:.2f}% tax "
                            f"({computed_tax:.2f}) = {expected_total:.2f}, which differs "
                            f"from total {data.total:.2f}."
                        ),
                    )
                )
        elif data.tax_rate is None:
            expected_total = round(data.subtotal, 2)
            diff = round(abs(expected_total - data.total), 6)
            if diff > MATH_TOLERANCE:
                issues.append(
                    ValidationIssue(
                        code="TOTAL_MATH_MISMATCH",
                        field="total",
                        severity="error",
                        message=(
                            f"Subtotal ({data.subtotal:.2f}) + tax (0.00) = "
                            f"{expected_total:.2f}, which differs from total {data.total:.2f}."
                        ),
                    )
                )

    for field_name in _CONFIDENCE_CHECKED_FIELDS:
        val = getattr(data, field_name)
        is_required = field_name in ("vendor_name", "invoice_number", "invoice_date", "total")
        if val is None and not is_required:
            continue
        score = getattr(confidences, field_name)
        if score < CONFIDENCE_THRESHOLD:
            issues.append(
                ValidationIssue(
                    code="LOW_CONFIDENCE",
                    field=field_name,
                    severity="warning",
                    message=(
                        f"Field '{field_name}' confidence {score:.2f} is below "
                        f"threshold {CONFIDENCE_THRESHOLD:.2f}."
                    ),
                )
            )

    if data.line_items and confidences.line_items < CONFIDENCE_THRESHOLD:
        issues.append(
            ValidationIssue(
                code="LOW_CONFIDENCE",
                field="line_items",
                severity="warning",
                message=(
                    f"Line items confidence {confidences.line_items:.2f} is below "
                    f"threshold {CONFIDENCE_THRESHOLD:.2f}."
                ),
            )
        )

    status: Literal["auto_approved", "needs_review"] = (
        "auto_approved" if not issues else "needs_review"
    )
    return issues, status
