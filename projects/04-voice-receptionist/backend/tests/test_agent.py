from pathlib import Path

from voice_receptionist.agent import MockReceptionist, handle_turn, sanitize_voice_text
from voice_receptionist.store import ReceptionistStore


def test_sanitize_voice_text_strips_markdown() -> None:
    raw = "## Confirmed!\n- **Time**: `09:00`\n- *Code*: HV-1234"
    cleaned = sanitize_voice_text(raw)
    assert "#" not in cleaned
    assert "*" not in cleaned
    assert "`" not in cleaned
    assert "HV-1234" in cleaned


def test_mock_receptionist_books_faq_and_escalates(tmp_path: Path) -> None:
    store = ReceptionistStore(tmp_path / "clinic.db")
    agent = MockReceptionist()

    t1 = handle_turn(
        store=store,
        agent=agent,
        user_text="What are your clinic hours?",
        model="openai/gpt-4o-mini",
    )
    assert any(tc.tool_name == "lookup_clinic_faq" for tc in t1.tool_calls)
    assert "Monday" in t1.assistant_text

    t2 = handle_turn(
        store=store,
        agent=agent,
        call_id=t1.call_id,
        user_text="Book a cleaning for Maya Lin phone 876-555-0199 on 2026-12-07 at 10:00",
        model="openai/gpt-4o-mini",
    )
    assert any(tc.tool_name == "book_appointment" for tc in t2.tool_calls)
    assert len(store.list_appointments(include_cancelled=False)) == 1

    t3 = handle_turn(
        store=store,
        agent=agent,
        call_id=t1.call_id,
        user_text="I have severe bleeding and swelling after knocking out a tooth, my name is Andre Brown 876-555-0188",
        model="openai/gpt-4o-mini",
    )
    assert any(tc.tool_name == "escalate_to_human" for tc in t3.tool_calls)
    assert len(store.list_escalations()) == 1

    detail = store.get_call(t1.call_id)
    assert detail is not None
    assert len(detail.turns) == 3
