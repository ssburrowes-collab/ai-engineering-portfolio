"""SQLite persistence repository for invoices and human review audit events."""

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Literal
import uuid

from invoice_processor.models import (
    FieldConfidences,
    InvoiceData,
    InvoiceRecord,
    InvoiceSummary,
    ReviewEvent,
    ValidationIssue,
)

_STATUS_KEYS = ("needs_review", "auto_approved", "approved", "rejected")


class InvoiceRepository:
    """Persists extracted invoices, human edits, and review audit events."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def init_schema(self) -> None:
        """Create invoices and review_events tables if absent."""
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS invoices (
                    id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    page_count INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    extracted_data_json TEXT NOT NULL,
                    current_data_json TEXT NOT NULL,
                    confidences_json TEXT NOT NULL,
                    issues_json TEXT NOT NULL,
                    model TEXT NOT NULL,
                    prompt_version TEXT NOT NULL,
                    latency_ms INTEGER NOT NULL,
                    prompt_tokens INTEGER NOT NULL,
                    completion_tokens INTEGER NOT NULL,
                    cost_usd REAL NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS review_events (
                    id TEXT PRIMARY KEY,
                    invoice_id TEXT NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
                    action TEXT NOT NULL,
                    note TEXT,
                    before_data_json TEXT NOT NULL,
                    after_data_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    def create_invoice(self, record: InvoiceRecord) -> InvoiceRecord:
        """Insert a newly extracted invoice record."""
        self.init_schema()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO invoices (
                    id, filename, mime_type, page_count, status,
                    extracted_data_json, current_data_json, confidences_json, issues_json,
                    model, prompt_version, latency_ms, prompt_tokens, completion_tokens,
                    cost_usd, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.filename,
                    record.mime_type,
                    record.page_count,
                    record.status,
                    record.extracted_data.model_dump_json(),
                    record.current_data.model_dump_json(),
                    record.confidences.model_dump_json(),
                    json.dumps([i.model_dump() for i in record.issues]),
                    record.model,
                    record.prompt_version,
                    record.latency_ms,
                    record.prompt_tokens,
                    record.completion_tokens,
                    record.cost_usd,
                    record.created_at,
                    record.updated_at,
                ),
            )
        return record

    def _row_to_record(
        self, row: sqlite3.Row, events: list[ReviewEvent]
    ) -> InvoiceRecord:
        return InvoiceRecord(
            id=row["id"],
            filename=row["filename"],
            mime_type=row["mime_type"],
            page_count=row["page_count"],
            status=row["status"],
            extracted_data=InvoiceData.model_validate_json(row["extracted_data_json"]),
            current_data=InvoiceData.model_validate_json(row["current_data_json"]),
            confidences=FieldConfidences.model_validate_json(row["confidences_json"]),
            issues=[ValidationIssue.model_validate(i) for i in json.loads(row["issues_json"])],
            model=row["model"],
            prompt_version=row["prompt_version"],
            latency_ms=row["latency_ms"],
            prompt_tokens=row["prompt_tokens"],
            completion_tokens=row["completion_tokens"],
            cost_usd=row["cost_usd"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            review_events=events,
        )

    def get_invoice(self, invoice_id: str) -> InvoiceRecord | None:
        """Fetch an invoice and its chronological review_events."""
        self.init_schema()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM invoices WHERE id = ?", (invoice_id,)
            ).fetchone()
            if row is None:
                return None
            ev_rows = conn.execute(
                "SELECT * FROM review_events WHERE invoice_id = ? ORDER BY created_at ASC, rowid ASC",
                (invoice_id,),
            ).fetchall()

        events = [
            ReviewEvent(
                id=r["id"],
                invoice_id=r["invoice_id"],
                action=r["action"],
                note=r["note"],
                before_data=InvoiceData.model_validate_json(r["before_data_json"]),
                after_data=InvoiceData.model_validate_json(r["after_data_json"]),
                created_at=r["created_at"],
            )
            for r in ev_rows
        ]
        return self._row_to_record(row, events)

    def list_invoices(
        self, status: str | None = None
    ) -> tuple[list[InvoiceSummary], dict[str, int]]:
        """List invoices newest first (optionally filtered) plus status counts."""
        self.init_schema()
        with self._connect() as conn:
            count_rows = conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM invoices GROUP BY status"
            ).fetchall()
            counts: dict[str, int] = {k: 0 for k in _STATUS_KEYS}
            for cr in count_rows:
                counts[cr["status"]] = int(cr["cnt"])
            counts["all"] = sum(counts.values())

            if status and status != "all":
                rows = conn.execute(
                    "SELECT * FROM invoices WHERE status = ? ORDER BY created_at DESC, rowid DESC",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM invoices ORDER BY created_at DESC, rowid DESC"
                ).fetchall()

        summaries: list[InvoiceSummary] = []
        for row in rows:
            current_data = InvoiceData.model_validate_json(row["current_data_json"])
            issues = [
                ValidationIssue.model_validate(i)
                for i in json.loads(row["issues_json"])
            ]
            summaries.append(
                InvoiceSummary(
                    id=row["id"],
                    filename=row["filename"],
                    mime_type=row["mime_type"],
                    page_count=row["page_count"],
                    status=row["status"],
                    vendor_name=current_data.vendor_name,
                    invoice_number=current_data.invoice_number,
                    total=current_data.total,
                    currency=current_data.currency,
                    issue_count=len(issues),
                    error_count=sum(1 for i in issues if i.severity == "error"),
                    model=row["model"],
                    cost_usd=row["cost_usd"],
                    created_at=row["created_at"],
                    updated_at=row["updated_at"],
                )
            )
        return summaries, counts

    def update_after_review(
        self,
        invoice_id: str,
        *,
        status: str,
        current_data: InvoiceData,
        confidences: FieldConfidences,
        issues: list[ValidationIssue],
        action: Literal["approved", "rejected", "edited"],
        note: str | None,
    ) -> InvoiceRecord:
        """Persist human edits/decision and append a ReviewEvent snapshot atomically."""
        self.init_schema()
        now = datetime.now(timezone.utc).isoformat()
        event_id = uuid.uuid4().hex[:12]

        conn = self._connect()
        conn.isolation_level = None
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT current_data_json FROM invoices WHERE id = ?",
                (invoice_id,),
            ).fetchone()
            if row is None:
                conn.execute("ROLLBACK")
                raise KeyError(f"Invoice '{invoice_id}' not found.")

            before_data_json = row["current_data_json"]
            conn.execute(
                """
                UPDATE invoices
                SET status = ?,
                    current_data_json = ?,
                    confidences_json = ?,
                    issues_json = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    status,
                    current_data.model_dump_json(),
                    confidences.model_dump_json(),
                    json.dumps([i.model_dump() for i in issues]),
                    now,
                    invoice_id,
                ),
            )
            conn.execute(
                """
                INSERT INTO review_events (
                    id, invoice_id, action, note, before_data_json, after_data_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    invoice_id,
                    action,
                    note,
                    before_data_json,
                    current_data.model_dump_json(),
                    now,
                ),
            )
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

        updated = self.get_invoice(invoice_id)
        assert updated is not None
        return updated
