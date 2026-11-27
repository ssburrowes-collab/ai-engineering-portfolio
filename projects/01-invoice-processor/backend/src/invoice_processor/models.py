"""Pydantic v2 domain and API schemas for the invoice processor."""

from typing import Literal

from pydantic import BaseModel, Field


class LineItem(BaseModel):
    """Single billed line item on an invoice."""

    description: str
    quantity: float | None = None
    unit_price: float | None = None
    amount: float


class InvoiceData(BaseModel):
    """Structured invoice payload extracted by the model or edited by a human."""

    vendor_name: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = None
    due_date: str | None = None
    currency: str | None = None
    line_items: list[LineItem] = Field(default_factory=list)
    subtotal: float | None = None
    tax: float | None = None
    tax_rate: float | None = None
    total: float | None = None


class FieldConfidences(BaseModel):
    """Per-field model confidence scores in [0.0, 1.0]."""

    vendor_name: float = Field(ge=0.0, le=1.0)
    invoice_number: float = Field(ge=0.0, le=1.0)
    invoice_date: float = Field(ge=0.0, le=1.0)
    due_date: float = Field(ge=0.0, le=1.0)
    currency: float = Field(ge=0.0, le=1.0)
    subtotal: float = Field(ge=0.0, le=1.0)
    tax: float = Field(ge=0.0, le=1.0)
    tax_rate: float = Field(default=1.0, ge=0.0, le=1.0)
    total: float = Field(ge=0.0, le=1.0)
    line_items: float = Field(ge=0.0, le=1.0)


class ValidationIssue(BaseModel):
    """Single deterministic rule failure or low-confidence flag."""

    code: str
    field: str
    severity: Literal["error", "warning"]
    message: str


class ExtractionResult(BaseModel):
    """Result returned by an invoice extractor plus validation output."""

    data: InvoiceData
    confidences: FieldConfidences
    issues: list[ValidationIssue] = Field(default_factory=list)
    status: Literal["auto_approved", "needs_review"]
    model: str
    prompt_version: str
    latency_ms: int
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float


class ReviewEvent(BaseModel):
    """Persisted audit event for a human review action."""

    id: str
    invoice_id: str
    action: Literal["approved", "rejected", "edited"]
    note: str | None = None
    before_data: InvoiceData
    after_data: InvoiceData
    created_at: str


class InvoiceSummary(BaseModel):
    """Lightweight invoice row for queue tables."""

    id: str
    filename: str
    mime_type: str
    page_count: int
    status: Literal["auto_approved", "needs_review", "approved", "rejected"]
    vendor_name: str | None = None
    invoice_number: str | None = None
    total: float | None = None
    currency: str | None = None
    issue_count: int
    error_count: int
    model: str
    cost_usd: float
    created_at: str
    updated_at: str


class InvoiceRecord(BaseModel):
    """Complete stored invoice record including audit history."""

    id: str
    filename: str
    mime_type: str
    page_count: int
    status: Literal["auto_approved", "needs_review", "approved", "rejected"]
    extracted_data: InvoiceData
    current_data: InvoiceData
    confidences: FieldConfidences
    issues: list[ValidationIssue]
    model: str
    prompt_version: str
    latency_ms: int
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    created_at: str
    updated_at: str
    review_events: list[ReviewEvent] = Field(default_factory=list)


class ModelInfo(BaseModel):
    """Supported OpenRouter model metadata."""

    id: str
    label: str
    prompt_per_1m_usd: float
    completion_per_1m_usd: float


class ValidateResponse(BaseModel):
    """Dry-run validation result returned by POST /validate."""

    issues: list[ValidationIssue]
    confidences: FieldConfidences
    would_be_status: Literal["auto_approved", "needs_review"]
    has_errors: bool


class ReviewRequest(BaseModel):
    """Reviewer submission payload for POST /review."""

    action: Literal["approved", "rejected", "edited"]
    data: InvoiceData
    note: str | None = None


class RunEvalRequest(BaseModel):
    """Request payload for triggering an evaluation suite run."""

    model: str | None = None
    prompt_version: str = "v1"
    mode: Literal["mock", "live"] = "mock"
    max_cost_usd: float | None = None
