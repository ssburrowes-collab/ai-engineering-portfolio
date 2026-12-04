"""Pydantic data models for the Voice Receptionist."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class ModelInfo(BaseModel):
    id: str
    label: str
    prompt_per_1m_usd: float
    completion_per_1m_usd: float


class AppointmentRecord(BaseModel):
    confirmation_code: str
    patient_name: str
    phone: str
    date: str
    time_slot: str
    service_type: str
    status: Literal["booked", "cancelled"] = "booked"
    created_at: str


class EscalationRecord(BaseModel):
    ticket_id: str
    call_id: str
    caller_name: str
    callback_phone: str
    reason: str
    urgency: Literal["low", "medium", "urgent"]
    created_at: str


class ToolCallRecord(BaseModel):
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] = Field(default_factory=dict)


class TurnRecord(BaseModel):
    turn_id: str
    call_id: str
    user_text: str
    assistant_text: str
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    model: str
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    budget_exceeded: bool = False
    created_at: str


class CallSummary(BaseModel):
    call_id: str
    turn_count: int
    total_cost_usd: float
    created_at: str
    updated_at: str


class CallDetail(BaseModel):
    call_id: str
    turns: list[TurnRecord] = Field(default_factory=list)
    created_at: str
    updated_at: str


class TurnRequest(BaseModel):
    call_id: str | None = None
    user_text: str = Field(min_length=1, max_length=1000)
    model: str | None = None
    max_cost_usd: float = Field(default=0.05, ge=0.0, le=1.0)

    @field_validator("call_id")
    @classmethod
    def normalize_call_id(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None

    @field_validator("user_text")
    @classmethod
    def strip_user_text(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("user_text must not be blank")
        return cleaned


class EvalRunRequest(BaseModel):
    mode: Literal["mock", "live"] = "mock"
    model: str | None = None
    max_cost_usd: float | None = Field(default=None, ge=0.0)
