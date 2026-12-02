"""SQLite store for calls, turns, appointments, and human escalations."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from voice_receptionist.models import (
    AppointmentRecord,
    CallDetail,
    CallSummary,
    EscalationRecord,
    ToolCallRecord,
    TurnRecord,
)


class SlotUnavailableError(ValueError):
    """Raised when attempting to double-book an occupied appointment slot."""


class ReceptionistStore:
    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.init_schema()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def init_schema(self) -> None:
        with closing(self._connect()) as conn:
            with conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS calls (
                        call_id TEXT PRIMARY KEY,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS turns (
                        turn_id TEXT PRIMARY KEY,
                        call_id TEXT NOT NULL REFERENCES calls(call_id) ON DELETE CASCADE,
                        user_text TEXT NOT NULL,
                        assistant_text TEXT NOT NULL,
                        tool_calls_json TEXT NOT NULL,
                        model TEXT NOT NULL,
                        latency_ms INTEGER NOT NULL,
                        prompt_tokens INTEGER NOT NULL,
                        completion_tokens INTEGER NOT NULL,
                        cost_usd REAL NOT NULL,
                        budget_exceeded INTEGER NOT NULL,
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS appointments (
                        confirmation_code TEXT PRIMARY KEY,
                        patient_name TEXT NOT NULL,
                        phone TEXT NOT NULL,
                        date TEXT NOT NULL,
                        time_slot TEXT NOT NULL,
                        service_type TEXT NOT NULL,
                        status TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );

                    CREATE UNIQUE INDEX IF NOT EXISTS idx_appointments_active_slot
                    ON appointments(date, time_slot)
                    WHERE status = 'booked';

                    CREATE TABLE IF NOT EXISTS escalations (
                        ticket_id TEXT PRIMARY KEY,
                        call_id TEXT NOT NULL,
                        caller_name TEXT NOT NULL,
                        callback_phone TEXT NOT NULL,
                        reason TEXT NOT NULL,
                        urgency TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );
                    """
                )

    def save_turn(self, turn: TurnRecord) -> None:
        with closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO calls (call_id, created_at, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(call_id) DO UPDATE SET updated_at = excluded.updated_at
                    """,
                    (turn.call_id, turn.created_at, turn.created_at),
                )
                conn.execute(
                    """
                    INSERT INTO turns (
                        turn_id, call_id, user_text, assistant_text, tool_calls_json,
                        model, latency_ms, prompt_tokens, completion_tokens,
                        cost_usd, budget_exceeded, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        turn.turn_id,
                        turn.call_id,
                        turn.user_text,
                        turn.assistant_text,
                        json.dumps([tc.model_dump(mode="json") for tc in turn.tool_calls]),
                        turn.model,
                        turn.latency_ms,
                        turn.prompt_tokens,
                        turn.completion_tokens,
                        turn.cost_usd,
                        1 if turn.budget_exceeded else 0,
                        turn.created_at,
                    ),
                )

    def list_calls(self, limit: int = 50) -> list[CallSummary]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT c.call_id, c.created_at, c.updated_at,
                       COUNT(t.turn_id) AS turn_count,
                       COALESCE(SUM(t.cost_usd), 0.0) AS total_cost_usd
                FROM calls c
                LEFT JOIN turns t ON t.call_id = c.call_id
                GROUP BY c.call_id
                ORDER BY c.updated_at DESC, c.rowid DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            CallSummary(
                call_id=r["call_id"],
                turn_count=int(r["turn_count"]),
                total_cost_usd=float(r["total_cost_usd"]),
                created_at=r["created_at"],
                updated_at=r["updated_at"],
            )
            for r in rows
        ]

    def get_call(self, call_id: str) -> CallDetail | None:
        with closing(self._connect()) as conn:
            crow = conn.execute("SELECT * FROM calls WHERE call_id = ?", (call_id,)).fetchone()
            if crow is None:
                return None
            trows = conn.execute(
                "SELECT * FROM turns WHERE call_id = ? ORDER BY created_at ASC, rowid ASC",
                (call_id,),
            ).fetchall()
        turns = [
            TurnRecord(
                turn_id=r["turn_id"],
                call_id=r["call_id"],
                user_text=r["user_text"],
                assistant_text=r["assistant_text"],
                tool_calls=[ToolCallRecord.model_validate(x) for x in json.loads(r["tool_calls_json"])],
                model=r["model"],
                latency_ms=int(r["latency_ms"]),
                prompt_tokens=int(r["prompt_tokens"]),
                completion_tokens=int(r["completion_tokens"]),
                cost_usd=float(r["cost_usd"]),
                budget_exceeded=bool(r["budget_exceeded"]),
                created_at=r["created_at"],
            )
            for r in trows
        ]
        return CallDetail(
            call_id=crow["call_id"],
            turns=turns,
            created_at=crow["created_at"],
            updated_at=crow["updated_at"],
        )

    def delete_call(self, call_id: str) -> bool:
        with closing(self._connect()) as conn:
            with conn:
                cur = conn.execute("DELETE FROM calls WHERE call_id = ?", (call_id,))
                return cur.rowcount > 0

    def booked_slots_for_date(self, date_str: str) -> set[str]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT time_slot FROM appointments WHERE date = ? AND status = 'booked'",
                (date_str,),
            ).fetchall()
        return {str(r["time_slot"]) for r in rows}

    def create_appointment(
        self,
        *,
        patient_name: str,
        phone: str,
        date: str,
        time_slot: str,
        service_type: str,
    ) -> AppointmentRecord:
        now = datetime.now(timezone.utc).isoformat()
        for _ in range(3):
            code = f"HV-{uuid.uuid4().hex[:6].upper()}"
            try:
                with closing(self._connect()) as conn:
                    with conn:
                        conn.execute(
                            """
                            INSERT INTO appointments (
                                confirmation_code, patient_name, phone, date,
                                time_slot, service_type, status, created_at
                            ) VALUES (?, ?, ?, ?, ?, ?, 'booked', ?)
                            """,
                            (code, patient_name, phone, date, time_slot, service_type, now),
                        )
                return AppointmentRecord(
                    confirmation_code=code,
                    patient_name=patient_name,
                    phone=phone,
                    date=date,
                    time_slot=time_slot,
                    service_type=service_type,
                    status="booked",
                    created_at=now,
                )
            except sqlite3.IntegrityError as exc:
                if "confirmation_code" in str(exc):
                    continue
                raise SlotUnavailableError(f"Slot {date} {time_slot} is already booked.") from exc
        raise RuntimeError("Failed to generate a unique confirmation code.")

    def reschedule_appointment(
        self, confirmation_code: str, new_date: str, new_time_slot: str
    ) -> AppointmentRecord | None:
        code = confirmation_code.strip().upper()
        try:
            with closing(self._connect()) as conn:
                with conn:
                    row = conn.execute(
                        "SELECT * FROM appointments WHERE confirmation_code = ? AND status = 'booked'",
                        (code,),
                    ).fetchone()
                    if row is None:
                        return None
                    conn.execute(
                        """
                        UPDATE appointments
                        SET date = ?, time_slot = ?
                        WHERE confirmation_code = ? AND status = 'booked'
                        """,
                        (new_date, new_time_slot, code),
                    )
                    updated = conn.execute(
                        "SELECT * FROM appointments WHERE confirmation_code = ?", (code,)
                    ).fetchone()
        except sqlite3.IntegrityError as exc:
            raise SlotUnavailableError(f"Slot {new_date} {new_time_slot} is already booked.") from exc
        if updated is None:
            return None
        return AppointmentRecord(**dict(updated))

    def cancel_appointment(self, confirmation_code: str) -> AppointmentRecord | None:
        code = confirmation_code.strip().upper()
        with closing(self._connect()) as conn:
            with conn:
                row = conn.execute(
                    "SELECT * FROM appointments WHERE confirmation_code = ? AND status = 'booked'",
                    (code,),
                ).fetchone()
                if row is None:
                    return None
                conn.execute(
                    "UPDATE appointments SET status = 'cancelled' WHERE confirmation_code = ?",
                    (code,),
                )
                updated = conn.execute(
                    "SELECT * FROM appointments WHERE confirmation_code = ?", (code,)
                ).fetchone()
        return AppointmentRecord(**dict(updated)) if updated else None

    def list_appointments(self, include_cancelled: bool = True) -> list[AppointmentRecord]:
        with closing(self._connect()) as conn:
            if include_cancelled:
                rows = conn.execute(
                    "SELECT * FROM appointments ORDER BY date ASC, time_slot ASC"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM appointments WHERE status = 'booked' ORDER BY date ASC, time_slot ASC"
                ).fetchall()
        return [AppointmentRecord(**dict(r)) for r in rows]

    def create_escalation(
        self,
        *,
        call_id: str,
        caller_name: str,
        callback_phone: str,
        reason: str,
        urgency: Literal["low", "medium", "urgent"],
    ) -> EscalationRecord:
        ticket_id = f"ESC-{uuid.uuid4().hex[:6].upper()}"
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO escalations (
                        ticket_id, call_id, caller_name, callback_phone,
                        reason, urgency, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (ticket_id, call_id, caller_name, callback_phone, reason, urgency, now),
                )
        return EscalationRecord(
            ticket_id=ticket_id,
            call_id=call_id,
            caller_name=caller_name,
            callback_phone=callback_phone,
            reason=reason,
            urgency=urgency,
            created_at=now,
        )

    def list_escalations(self) -> list[EscalationRecord]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM escalations ORDER BY created_at DESC, rowid DESC"
            ).fetchall()
        return [EscalationRecord(**dict(r)) for r in rows]

    def counts(self) -> tuple[int, int, int]:
        with closing(self._connect()) as conn:
            calls_n = int(conn.execute("SELECT COUNT(*) FROM calls").fetchone()[0])
            appts_n = int(
                conn.execute("SELECT COUNT(*) FROM appointments WHERE status = 'booked'").fetchone()[0]
            )
            esc_n = int(conn.execute("SELECT COUNT(*) FROM escalations").fetchone()[0])
        return calls_n, appts_n, esc_n
