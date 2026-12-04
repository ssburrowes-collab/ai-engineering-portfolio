"""Bounded tool-calling voice receptionist agent (OpenRouter + offline mock)."""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Protocol

from openai import OpenAI
from pydantic import BaseModel

from voice_receptionist.models import ModelInfo, ToolCallRecord, TurnRecord
from voice_receptionist.store import ReceptionistStore
from voice_receptionist.tools import TOOL_SCHEMAS, execute_tool

SUPPORTED_CHAT_MODELS: list[ModelInfo] = [
    ModelInfo(
        id="openai/gpt-4o-mini",
        label="GPT-4o Mini",
        prompt_per_1m_usd=0.15,
        completion_per_1m_usd=0.60,
    ),
    ModelInfo(
        id="google/gemini-2.5-flash-lite",
        label="Gemini 2.5 Flash Lite",
        prompt_per_1m_usd=0.10,
        completion_per_1m_usd=0.40,
    ),
    ModelInfo(
        id="openai/gpt-4.1-mini",
        label="GPT-4.1 Mini",
        prompt_per_1m_usd=0.40,
        completion_per_1m_usd=1.60,
    ),
]

MODEL_MAP: dict[str, ModelInfo] = {m.id: m for m in SUPPORTED_CHAT_MODELS}

MAX_TOOL_CALLS_PER_TURN = 4

_DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
_TIME_RE = re.compile(r"\b([01]\d|2[0-3]):(00|30)\b")
_CODE_RE = re.compile(r"\b(HV-[A-Z0-9]{4,8})\b", re.IGNORECASE)
_PHONE_RE = re.compile(r"\b(\d{3}[-.\s]?\d{3}[-.\s]?\d{4})\b")
_STALL_RE = re.compile(
    r"\b(one moment|hold on|let me check|i(?:'ll| will) check|checking (?:the )?availability|just a (?:moment|second))\b",
    re.IGNORECASE,
)


class ReceptionistError(RuntimeError):
    """Raised when live receptionist generation fails."""


class AgentTurnOutput(BaseModel):
    assistant_text: str
    tool_calls: list[ToolCallRecord] = []
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    budget_exceeded: bool = False


class ReceptionistProtocol(Protocol):
    def respond(
        self,
        *,
        store: ReceptionistStore,
        call_id: str,
        history: list[TurnRecord],
        user_text: str,
        model: str,
        max_cost_usd: float = 0.05,
        prompt_version: str = "receptionist_v1",
    ) -> AgentTurnOutput: ...


def compute_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    info = MODEL_MAP.get(model)
    if info is None:
        return 0.0
    return (
        (prompt_tokens / 1_000_000.0) * info.prompt_per_1m_usd
        + (completion_tokens / 1_000_000.0) * info.completion_per_1m_usd
    )


_CONFIRM_WORDS = ("yes", "confirm", "go ahead", "book it", "sounds good", "correct", "please do")


def _build_calendar_context(today: date | None = None) -> str:
    base = today or datetime.now().date()
    tomorrow = base + timedelta(days=1)
    upcoming = [
        f"{(base + timedelta(days=i)).strftime('%A, %B %d, %Y')} ({(base + timedelta(days=i)).isoformat()})"
        for i in range(7)
    ]
    return (
        f"\n\nCurrent calendar:\n"
        f"- Today is {base.strftime('%A, %B %d, %Y')} ({base.isoformat()}).\n"
        f"- Tomorrow is {tomorrow.strftime('%A, %B %d, %Y')} ({tomorrow.isoformat()}).\n"
        f"- Next 7 days: " + "; ".join(upcoming) + "."
    )


def _extract_date_str(text: str, today: date | None = None) -> str | None:
    m = _DATE_RE.search(text)
    if m:
        return m.group(1)
    lower = text.lower()
    base = today or datetime.now().date()
    if "tomorrow" in lower:
        return (base + timedelta(days=1)).isoformat()
    if "today" in lower:
        return base.isoformat()
    return None


def sanitize_voice_text(text: str) -> str:
    cleaned = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    cleaned = re.sub(r"[#*_`]+", "", cleaned)
    cleaned = re.sub(r"^\s*[-+•]\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


class MockReceptionist:
    """Deterministic offline receptionist for tests and mock mode."""

    def __init__(self, today_override: date | None = None) -> None:
        self.today_override = today_override

    def respond(
        self,
        *,
        store: ReceptionistStore,
        call_id: str,
        history: list[TurnRecord],
        user_text: str,
        model: str,
        max_cost_usd: float = 0.05,
        prompt_version: str = "receptionist_v1",
    ) -> AgentTurnOutput:
        _ = (model, prompt_version)
        if max_cost_usd <= 0.0:
            return AgentTurnOutput(
                assistant_text="I have reached the cost limit for this call.",
                budget_exceeded=True,
            )

        lower = user_text.lower()
        tcs: list[ToolCallRecord] = []

        # Emergency or billing escalation
        if any(w in lower for w in ("bleeding", "swelling", "knocked out", "trauma", "emergency", "billing dispute")):
            phone_m = _PHONE_RE.search(user_text)
            urgency = "medium" if "billing" in lower else "urgent"
            args = {
                "caller_name": "Caller",
                "callback_phone": phone_m.group(1) if phone_m else "876-555-0000",
                "reason": user_text[:160],
                "urgency": urgency,
            }
            res = execute_tool(store, call_id, "escalate_to_human", args)
            tcs.append(ToolCallRecord(tool_name="escalate_to_human", arguments=args, result=res))
            ticket = res.get("escalation", {}).get("ticket_id", "ESC")
            return AgentTurnOutput(
                assistant_text=f"I am escalating this right away under ticket {ticket}. A team member will call you back shortly.",
                tool_calls=tcs,
            )

        # Confirmation turn for pending booking in history
        if history and any(w in lower for w in _CONFIRM_WORDS):
            prev_text = " ".join(t.user_text for t in history[-3:])
            dates_found = _DATE_RE.findall(prev_text)
            p_date = dates_found[-1] if dates_found else _extract_date_str(prev_text, self.today_override)
            times_found = list(_TIME_RE.finditer(prev_text))
            p_time = times_found[-1].group(0) if times_found else None
            phones_found = _PHONE_RE.findall(prev_text)
            p_phone = phones_found[-1] if phones_found else None
            if p_date and p_time and p_phone:
                service = "cleaning" if "clean" in prev_text.lower() else "checkup"
                book_args = {
                    "patient_name": "Patient",
                    "phone": p_phone,
                    "date": p_date,
                    "time_slot": p_time,
                    "service_type": service,
                }
                book_res = execute_tool(store, call_id, "book_appointment", book_args)
                tcs.append(ToolCallRecord(tool_name="book_appointment", arguments=book_args, result=book_res))
                if book_res.get("ok"):
                    code = book_res["appointment"]["confirmation_code"]
                    return AgentTurnOutput(
                        assistant_text=f"You are booked for a {service} on {book_args['date']} at {book_args['time_slot']}. Your confirmation code is {code}.",
                        tool_calls=tcs,
                    )
                return AgentTurnOutput(assistant_text=str(book_res.get("error", "That slot is unavailable.")), tool_calls=tcs)

        # Cancel (but not "cancellation policy")
        if "cancel" in lower and "policy" not in lower:
            code_m = _CODE_RE.search(user_text)
            if code_m:
                args = {"confirmation_code": code_m.group(1).upper()}
                res = execute_tool(store, call_id, "cancel_appointment", args)
                tcs.append(ToolCallRecord(tool_name="cancel_appointment", arguments=args, result=res))
                if res.get("ok"):
                    return AgentTurnOutput(
                        assistant_text=f"Your appointment {args['confirmation_code']} has been cancelled.",
                        tool_calls=tcs,
                    )
                return AgentTurnOutput(assistant_text=str(res.get("error", "Could not cancel.")), tool_calls=tcs)
            return AgentTurnOutput(assistant_text="Please share your confirmation code so I can cancel your appointment.")

        # Reschedule
        if "reschedule" in lower or "move" in lower:
            code_m = _CODE_RE.search(user_text)
            date_str = _extract_date_str(user_text, self.today_override)
            time_m = _TIME_RE.search(user_text)
            if code_m and date_str and time_m:
                args = {
                    "confirmation_code": code_m.group(1).upper(),
                    "new_date": date_str,
                    "new_time_slot": time_m.group(0),
                }
                res = execute_tool(store, call_id, "reschedule_appointment", args)
                tcs.append(ToolCallRecord(tool_name="reschedule_appointment", arguments=args, result=res))
                if res.get("ok"):
                    return AgentTurnOutput(
                        assistant_text=f"Appointment {args['confirmation_code']} is now rescheduled to {args['new_date']} at {args['new_time_slot']}.",
                        tool_calls=tcs,
                    )
                return AgentTurnOutput(assistant_text=str(res.get("error", "Could not reschedule.")), tool_calls=tcs)

        # Book or check availability (always ask confirmation before booking!)
        date_str = _extract_date_str(user_text, self.today_override)
        time_m = _TIME_RE.search(user_text)
        phone_m = _PHONE_RE.search(user_text)
        if date_str and time_m and phone_m:
            avail_args = {"date": date_str}
            avail_res = execute_tool(store, call_id, "check_availability", avail_args)
            tcs.append(ToolCallRecord(tool_name="check_availability", arguments=avail_args, result=avail_res))
            if not avail_res.get("ok"):
                return AgentTurnOutput(assistant_text=str(avail_res.get("error", "No slots available.")), tool_calls=tcs)
            if time_m.group(0) not in avail_res.get("open_slots", []):
                slots = ", ".join(avail_res["open_slots"][:4])
                return AgentTurnOutput(
                    assistant_text=f"Slot {time_m.group(0)} on {date_str} is already taken. Open slots are {slots}. Would you like one of those?",
                    tool_calls=tcs,
                )
            service = "cleaning" if "clean" in lower else "checkup"
            return AgentTurnOutput(
                assistant_text=f"I have {service} on {date_str} at {time_m.group(0)} with phone {phone_m.group(1)}. Should I go ahead and confirm this booking?",
                tool_calls=tcs,
            )

        if date_str:
            avail_args = {"date": date_str}
            avail_res = execute_tool(store, call_id, "check_availability", avail_args)
            tcs.append(ToolCallRecord(tool_name="check_availability", arguments=avail_args, result=avail_res))
            if avail_res.get("ok"):
                slots = ", ".join(avail_res["open_slots"][:4])
                return AgentTurnOutput(
                    assistant_text=f"We have openings on {avail_args['date']} at {slots}. Which time works best for you?",
                    tool_calls=tcs,
                )
            return AgentTurnOutput(assistant_text=str(avail_res.get("error", "No slots available.")), tool_calls=tcs)

        # FAQ (collect all matched topics, e.g. address + parking)
        faq_answers: list[str] = []
        seen_topics: set[str] = set()
        for kw, topic_key in [
            ("hours", "hours"),
            ("open", "hours"),
            ("address", "address"),
            ("located", "address"),
            ("where", "address"),
            ("parking", "parking"),
            ("insurance", "insurance"),
            ("pricing", "pricing"),
            ("cost", "pricing"),
            ("price", "pricing"),
            ("cancellation", "cancellation"),
        ]:
            if kw in lower and topic_key not in seen_topics:
                seen_topics.add(topic_key)
                args = {"topic": topic_key}
                res = execute_tool(store, call_id, "lookup_clinic_faq", args)
                tcs.append(ToolCallRecord(tool_name="lookup_clinic_faq", arguments=args, result=res))
                if res.get("ok"):
                    faq_answers.append(str(res["answer"]))
        if faq_answers:
            return AgentTurnOutput(assistant_text=" ".join(faq_answers), tool_calls=tcs)

        return AgentTurnOutput(
            assistant_text="I would be happy to help. Could you share your name, phone number, and preferred date and time?"
        )


class OpenRouterReceptionist:
    """Live OpenRouter tool-calling receptionist with bounded tool loop and cost cap."""

    def __init__(
        self,
        *,
        api_key: str,
        prompts_dir: Path,
        client: Any | None = None,
    ) -> None:
        self.api_key = api_key
        self.prompts_dir = prompts_dir
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            if not self.api_key:
                raise ReceptionistError("OPENROUTER_API_KEY is not configured.")
            self._client = OpenAI(
                base_url="https://openrouter.ai/api/v1",
                api_key=self.api_key,
                timeout=20.0,
            )
        return self._client

    def _load_prompt(self, prompt_version: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", prompt_version):
            raise ReceptionistError(f"Invalid prompt_version '{prompt_version}'.")
        path = self.prompts_dir / f"{prompt_version}.txt"
        if not path.exists():
            raise ReceptionistError(f"Prompt version '{prompt_version}' not found.")
        return path.read_text(encoding="utf-8").strip()

    def respond(
        self,
        *,
        store: ReceptionistStore,
        call_id: str,
        history: list[TurnRecord],
        user_text: str,
        model: str,
        max_cost_usd: float = 0.05,
        prompt_version: str = "receptionist_v1",
    ) -> AgentTurnOutput:
        if model not in MODEL_MAP:
            raise ReceptionistError(f"Unsupported model '{model}'. Allowed: {', '.join(MODEL_MAP)}.")
        prior_cost = sum(t.cost_usd for t in history)
        if max_cost_usd <= 0.0 or prior_cost >= max_cost_usd:
            return AgentTurnOutput(
                assistant_text="I have reached the cost limit for this call.",
                budget_exceeded=True,
            )

        system_prompt = self._load_prompt(prompt_version) + _build_calendar_context()
        client = self._get_client()

        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        for prev in history[-8:]:
            messages.append({"role": "user", "content": prev.user_text})
            messages.append({"role": "assistant", "content": prev.assistant_text})
        messages.append({"role": "user", "content": user_text})

        started = time.perf_counter()
        total_pt = 0
        total_ct = 0
        total_cost = 0.0
        tool_records: list[ToolCallRecord] = []
        nudged_stall = False

        for _ in range(MAX_TOOL_CALLS_PER_TURN + 1):
            try:
                resp = client.chat.completions.create(
                    model=model,
                    messages=messages,
                    tools=TOOL_SCHEMAS,
                    tool_choice="auto",
                    temperature=0.0,
                )
            except Exception as exc:
                raise ReceptionistError(f"OpenRouter request failed: {type(exc).__name__}: {exc}") from exc

            usage = getattr(resp, "usage", None)
            pt = int(getattr(usage, "prompt_tokens", 0) or 0)
            ct = int(getattr(usage, "completion_tokens", 0) or 0)
            total_pt += pt
            total_ct += ct
            total_cost = compute_cost_usd(model, total_pt, total_ct)

            if not getattr(resp, "choices", None):
                raise ReceptionistError("OpenRouter returned empty choices.")

            msg = resp.choices[0].message
            raw_tool_calls = getattr(msg, "tool_calls", None) or []

            if not raw_tool_calls:
                spoken = sanitize_voice_text(msg.content or "")
                if (
                    not nudged_stall
                    and not tool_records
                    and _STALL_RE.search(spoken)
                    and (prior_cost + total_cost) < max_cost_usd
                ):
                    nudged_stall = True
                    messages.append({"role": "assistant", "content": spoken})
                    messages.append(
                        {
                            "role": "user",
                            "content": "Do not stall or say one moment. Call the appropriate tool right now and return the actual result.",
                        }
                    )
                    continue
                return AgentTurnOutput(
                    assistant_text=spoken or "How else can I help you today?",
                    tool_calls=tool_records,
                    latency_ms=int((time.perf_counter() - started) * 1000),
                    prompt_tokens=total_pt,
                    completion_tokens=total_ct,
                    cost_usd=total_cost,
                )

            messages.append(
                {
                    "role": "assistant",
                    "content": msg.content or "",
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }
                        for tc in raw_tool_calls
                    ],
                }
            )

            if prior_cost + total_cost >= max_cost_usd:
                return AgentTurnOutput(
                    assistant_text="I have reached the cost limit for this call.",
                    tool_calls=tool_records,
                    latency_ms=int((time.perf_counter() - started) * 1000),
                    prompt_tokens=total_pt,
                    completion_tokens=total_ct,
                    cost_usd=total_cost,
                    budget_exceeded=True,
                )

            remaining_tools = MAX_TOOL_CALLS_PER_TURN - len(tool_records)
            if remaining_tools <= 0:
                break

            for tc in raw_tool_calls[:remaining_tools]:
                try:
                    parsed_args = json.loads(tc.function.arguments or "{}")
                    if not isinstance(parsed_args, dict):
                        raise json.JSONDecodeError("Expected JSON object", "", 0)
                except json.JSONDecodeError:
                    result = {"ok": False, "error": "Invalid tool arguments JSON."}
                    tool_records.append(
                        ToolCallRecord(tool_name=tc.function.name, arguments={}, result=result)
                    )
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "content": json.dumps(result),
                        }
                    )
                    continue
                result = execute_tool(store, call_id, tc.function.name, parsed_args)
                tool_records.append(
                    ToolCallRecord(tool_name=tc.function.name, arguments=parsed_args, result=result)
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(result),
                    }
                )

        return AgentTurnOutput(
            assistant_text="I completed the requested checks. Please let me know if you need anything else.",
            tool_calls=tool_records,
            latency_ms=int((time.perf_counter() - started) * 1000),
            prompt_tokens=total_pt,
            completion_tokens=total_ct,
            cost_usd=total_cost,
        )


def handle_turn(
    *,
    store: ReceptionistStore,
    agent: ReceptionistProtocol,
    user_text: str,
    model: str = "openai/gpt-4o-mini",
    call_id: str | None = None,
    max_cost_usd: float = 0.05,
    prompt_version: str = "receptionist_v1",
) -> TurnRecord:
    cid = call_id or f"call_{uuid.uuid4().hex[:10]}"
    existing = store.get_call(cid)
    history = existing.turns if existing else []

    out = agent.respond(
        store=store,
        call_id=cid,
        history=history,
        user_text=user_text,
        model=model,
        max_cost_usd=max_cost_usd,
        prompt_version=prompt_version,
    )

    turn = TurnRecord(
        turn_id=uuid.uuid4().hex[:12],
        call_id=cid,
        user_text=user_text,
        assistant_text=out.assistant_text,
        tool_calls=out.tool_calls,
        model=model,
        latency_ms=out.latency_ms,
        prompt_tokens=out.prompt_tokens,
        completion_tokens=out.completion_tokens,
        cost_usd=out.cost_usd,
        budget_exceeded=out.budget_exceeded,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    store.save_turn(turn)
    return turn
