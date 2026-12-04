from pathlib import Path

from voice_receptionist.store import ReceptionistStore
from voice_receptionist.tools import execute_tool


def test_availability_booking_double_book_reschedule_and_cancel(tmp_path: Path) -> None:
    store = ReceptionistStore(tmp_path / "clinic.db")

    # 2026-12-07 is Monday; 2026-12-06 is Sunday (weekend)
    wknd = execute_tool(store, "call_1", "check_availability", {"date": "2026-12-06"})
    assert wknd["ok"] is False

    avail = execute_tool(store, "call_1", "check_availability", {"date": "2026-12-07"})
    assert avail["ok"] is True
    assert "09:00" in avail["open_slots"]

    # Incomplete 5-digit phone must be rejected
    bad_phone = execute_tool(
        store,
        "call_1",
        "book_appointment",
        {
            "patient_name": "Shemar",
            "phone": "89658",
            "date": "2026-12-07",
            "time_slot": "09:00",
            "service_type": "cleaning",
        },
    )
    assert bad_phone["ok"] is False

    booked = execute_tool(
        store,
        "call_1",
        "book_appointment",
        {
            "patient_name": "Maya Lin",
            "phone": "876-555-0199",
            "date": "2026-12-07",
            "time_slot": "09:00",
            "service_type": "cleaning",
        },
    )
    assert booked["ok"] is True
    code = booked["appointment"]["confirmation_code"]
    assert code.startswith("HV-")

    # Double-booking the same slot must fail
    dup = execute_tool(
        store,
        "call_2",
        "book_appointment",
        {
            "patient_name": "Devon Grant",
            "phone": "876-555-0144",
            "date": "2026-12-07",
            "time_slot": "09:00",
            "service_type": "checkup",
        },
    )
    assert dup["ok"] is False

    # Reschedule to 11:00
    resched = execute_tool(
        store,
        "call_1",
        "reschedule_appointment",
        {"confirmation_code": code, "new_date": "2026-12-07", "new_time_slot": "11:00"},
    )
    assert resched["ok"] is True
    assert resched["appointment"]["time_slot"] == "11:00"

    # Cancel frees the slot
    canc = execute_tool(store, "call_1", "cancel_appointment", {"confirmation_code": code})
    assert canc["ok"] is True
    avail_after = execute_tool(store, "call_1", "check_availability", {"date": "2026-12-07"})
    assert "11:00" in avail_after["open_slots"]


def test_faq_and_escalation(tmp_path: Path) -> None:
    store = ReceptionistStore(tmp_path / "clinic.db")
    faq = execute_tool(store, "call_1", "lookup_clinic_faq", {"topic": "hours"})
    assert faq["ok"] is True
    assert "Monday" in faq["answer"]

    esc = execute_tool(
        store,
        "call_1",
        "escalate_to_human",
        {
            "caller_name": "Andre Brown",
            "callback_phone": "876-555-0188",
            "reason": "Severe swelling and bleeding after tooth injury",
            "urgency": "urgent",
        },
    )
    assert esc["ok"] is True
    assert esc["escalation"]["urgency"] == "urgent"
    assert len(store.list_escalations()) == 1
