"""Deterministic clinic tools and OpenAI function-calling schemas."""

from __future__ import annotations

from datetime import date as date_cls
import re
from typing import Any

from voice_receptionist.store import ReceptionistStore, SlotUnavailableError

STANDARD_SLOTS: list[str] = [
    "09:00",
    "10:00",
    "11:00",
    "13:00",
    "14:00",
    "15:00",
    "16:00",
]

CLINIC_FAQ: dict[str, str] = {
    "hours": "Harborview Dental Clinic is open Monday through Friday from 9:00 AM to 5:00 PM. We are closed on weekends.",
    "address": "We are located at 420 Harborview Boulevard, Suite 210, Kingston.",
    "parking": "Free patient parking is available in the rear garage off Ocean Street. Bring your ticket for validation.",
    "insurance": "We accept Delta Dental, Sagicor Health, Guardian Life, and BlueCross BlueShield PPO plans, plus direct card payments.",
    "pricing": "A routine cleaning and exam is $120, whitening is $250, and emergency exam visits start at $95.",
    "cancellation": "Please cancel or reschedule at least 24 hours in advance to avoid a $35 late cancellation fee.",
}

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "check_availability",
            "description": "Check open weekday appointment time slots for a given date (YYYY-MM-DD).",
            "parameters": {
                "type": "object",
                "properties": {
                    "date": {"type": "string", "description": "ISO date YYYY-MM-DD"},
                    "service_type": {"type": "string", "description": "Optional service type"},
                },
                "required": ["date"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "book_appointment",
            "description": "Book an appointment for a patient at an open weekday time slot.",
            "parameters": {
                "type": "object",
                "properties": {
                    "patient_name": {"type": "string"},
                    "phone": {"type": "string"},
                    "date": {"type": "string", "description": "ISO date YYYY-MM-DD"},
                    "time_slot": {"type": "string", "description": "HH:MM 24-hour slot, e.g. 09:00"},
                    "service_type": {"type": "string", "description": "cleaning, checkup, filling, whitening, or emergency"},
                },
                "required": ["patient_name", "phone", "date", "time_slot", "service_type"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reschedule_appointment",
            "description": "Move an existing booked appointment to a new open weekday date and time slot.",
            "parameters": {
                "type": "object",
                "properties": {
                    "confirmation_code": {"type": "string"},
                    "new_date": {"type": "string", "description": "ISO date YYYY-MM-DD"},
                    "new_time_slot": {"type": "string", "description": "HH:MM 24-hour slot"},
                },
                "required": ["confirmation_code", "new_date", "new_time_slot"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_appointment",
            "description": "Cancel an existing booked appointment by confirmation code.",
            "parameters": {
                "type": "object",
                "properties": {
                    "confirmation_code": {"type": "string"},
                },
                "required": ["confirmation_code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lookup_clinic_faq",
            "description": "Look up verified Harborview Dental Clinic policies: hours, address, parking, insurance, pricing, or cancellation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string"},
                },
                "required": ["topic"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "escalate_to_human",
            "description": "Escalate urgent dental emergencies (bleeding, severe swelling, trauma) or billing disputes to a human staff member.",
            "parameters": {
                "type": "object",
                "properties": {
                    "caller_name": {"type": "string"},
                    "callback_phone": {"type": "string"},
                    "reason": {"type": "string"},
                    "urgency": {"type": "string", "enum": ["low", "medium", "urgent"]},
                },
                "required": ["caller_name", "callback_phone", "reason", "urgency"],
            },
        },
    },
]


def _validate_weekday(date_str: str) -> tuple[bool, str]:
    try:
        d = date_cls.fromisoformat(date_str.strip())
    except ValueError:
        return False, f"Invalid date format '{date_str}'. Use YYYY-MM-DD."
    if d.weekday() >= 5:
        return False, f"{date_str} falls on a weekend. The clinic is open Monday through Friday."
    return True, d.isoformat()


def _arg_str(arguments: dict[str, Any], key: str, default: str = "") -> str:
    val = arguments.get(key)
    return default if val is None else str(val).strip()


def execute_tool(
    store: ReceptionistStore,
    call_id: str,
    tool_name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    if tool_name == "check_availability":
        raw_date = _arg_str(arguments, "date")
        ok, msg_or_date = _validate_weekday(raw_date)
        if not ok:
            return {"ok": False, "error": msg_or_date, "open_slots": []}
        booked = store.booked_slots_for_date(msg_or_date)
        open_slots = [s for s in STANDARD_SLOTS if s not in booked]
        return {"ok": True, "date": msg_or_date, "open_slots": open_slots}

    if tool_name == "book_appointment":
        patient_name = _arg_str(arguments, "patient_name")
        phone = _arg_str(arguments, "phone")
        raw_date = _arg_str(arguments, "date")
        time_slot = _arg_str(arguments, "time_slot")
        service_type = _arg_str(arguments, "service_type", "checkup") or "checkup"
        if not patient_name or not phone:
            return {"ok": False, "error": "patient_name and phone are required."}
        if len(re.sub(r"\D", "", phone)) < 7:
            return {
                "ok": False,
                "error": "Phone number looks incomplete (fewer than 7 digits). Please ask the caller for their full 10-digit phone number.",
            }
        ok, msg_or_date = _validate_weekday(raw_date)
        if not ok:
            return {"ok": False, "error": msg_or_date}
        if time_slot not in STANDARD_SLOTS:
            return {
                "ok": False,
                "error": f"Invalid time slot '{time_slot}'. Valid slots: {', '.join(STANDARD_SLOTS)}.",
            }
        try:
            appt = store.create_appointment(
                patient_name=patient_name,
                phone=phone,
                date=msg_or_date,
                time_slot=time_slot,
                service_type=service_type,
            )
        except SlotUnavailableError as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, "appointment": appt.model_dump(mode="json")}

    if tool_name == "reschedule_appointment":
        code = _arg_str(arguments, "confirmation_code")
        raw_date = _arg_str(arguments, "new_date")
        new_slot = _arg_str(arguments, "new_time_slot")
        ok, msg_or_date = _validate_weekday(raw_date)
        if not ok:
            return {"ok": False, "error": msg_or_date}
        if new_slot not in STANDARD_SLOTS:
            return {"ok": False, "error": f"Invalid time slot '{new_slot}'."}
        try:
            appt = store.reschedule_appointment(code, msg_or_date, new_slot)
        except SlotUnavailableError as exc:
            return {"ok": False, "error": str(exc)}
        if appt is None:
            return {"ok": False, "error": f"Active appointment '{code}' not found."}
        return {"ok": True, "appointment": appt.model_dump(mode="json")}

    if tool_name == "cancel_appointment":
        code = _arg_str(arguments, "confirmation_code")
        appt = store.cancel_appointment(code)
        if appt is None:
            return {"ok": False, "error": f"Active appointment '{code}' not found."}
        return {"ok": True, "appointment": appt.model_dump(mode="json")}

    if tool_name == "lookup_clinic_faq":
        topic = _arg_str(arguments, "topic").lower()
        if not topic:
            return {"ok": False, "error": "FAQ topic is required."}
        for key, answer in CLINIC_FAQ.items():
            if key in topic or (len(topic) >= 4 and topic in key):
                return {"ok": True, "topic": key, "answer": answer}
        if any(w in topic for w in ("cost", "price", "fee", "much")):
            return {"ok": True, "topic": "pricing", "answer": CLINIC_FAQ["pricing"]}
        if any(w in topic for w in ("open", "close", "time", "weekend")):
            return {"ok": True, "topic": "hours", "answer": CLINIC_FAQ["hours"]}
        if any(w in topic for w in ("where", "location", "directions")):
            return {"ok": True, "topic": "address", "answer": CLINIC_FAQ["address"]}
        return {"ok": False, "error": f"No FAQ entry found for '{topic}'."}

    if tool_name == "escalate_to_human":
        caller_name = _arg_str(arguments, "caller_name") or "Unknown caller"
        callback_phone = _arg_str(arguments, "callback_phone") or "Not provided"
        reason = _arg_str(arguments, "reason") or "Caller requested human assistance"
        raw_urg = _arg_str(arguments, "urgency", "medium").lower()
        urgency = raw_urg if raw_urg in ("low", "medium", "urgent") else "medium"
        esc = store.create_escalation(
            call_id=call_id,
            caller_name=caller_name,
            callback_phone=callback_phone,
            reason=reason,
            urgency=urgency,  # type: ignore[arg-type]
        )
        return {"ok": True, "escalation": esc.model_dump(mode="json")}

    return {"ok": False, "error": f"Unknown tool: {tool_name}"}
