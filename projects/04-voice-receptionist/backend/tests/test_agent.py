from datetime import date
from pathlib import Path
from types import SimpleNamespace

from voice_receptionist.agent import (
    MockReceptionist,
    OpenRouterReceptionist,
    _build_calendar_context,
    handle_turn,
    sanitize_voice_text,
)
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
    # Must ask for confirmation before booking
    assert len(store.list_appointments(include_cancelled=False)) == 0
    assert "confirm" in t2.assistant_text.lower()

    t2b = handle_turn(
        store=store,
        agent=agent,
        call_id=t1.call_id,
        user_text="Yes, please confirm.",
        model="openai/gpt-4o-mini",
    )
    assert any(tc.tool_name == "book_appointment" for tc in t2b.tool_calls)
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
    assert len(detail.turns) == 4


def test_relative_tomorrow_resolves_to_dec_5_2026(tmp_path: Path) -> None:
    cal = _build_calendar_context(date(2026, 12, 4))
    assert "2026-12-04" in cal
    assert "Saturday, December 05, 2026 (2026-12-05)" in cal

    store = ReceptionistStore(tmp_path / "clinic.db")
    agent = MockReceptionist(today_override=date(2026, 12, 4))
    turn = handle_turn(
        store=store,
        agent=agent,
        user_text="Can I book an appointment for tomorrow?",
        model="openai/gpt-4o-mini",
    )
    assert any(tc.tool_name == "check_availability" and tc.arguments.get("date") == "2026-12-05" for tc in turn.tool_calls)
    assert "weekend" in turn.assistant_text.lower()


def test_openrouter_receptionist_nudges_stalling_reply_to_call_tool(tmp_path: Path) -> None:
    prompts_dir = Path(__file__).resolve().parents[1] / "prompts"
    store = ReceptionistStore(tmp_path / "clinic.db")

    call_num = 0

    class _FakeCompletions:
        def create(self, **kwargs):
            nonlocal call_num
            call_num += 1
            if call_num == 1:
                return SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            message=SimpleNamespace(
                                content="I'll check the availability for Monday, December 7th. One moment, please.",
                                tool_calls=[],
                            )
                        )
                    ],
                    usage=SimpleNamespace(prompt_tokens=50, completion_tokens=15),
                )
            if call_num == 2:
                return SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            message=SimpleNamespace(
                                content="",
                                tool_calls=[
                                    SimpleNamespace(
                                        id="tc_1",
                                        function=SimpleNamespace(
                                            name="check_availability",
                                            arguments='{"date": "2026-12-07"}',
                                        ),
                                    )
                                ],
                            )
                        )
                    ],
                    usage=SimpleNamespace(prompt_tokens=60, completion_tokens=10),
                )
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content="We have openings on Monday, December 7th at 9:00 AM, 10:00 AM, and 11:00 AM.",
                            tool_calls=[],
                        )
                    )
                ],
                usage=SimpleNamespace(prompt_tokens=80, completion_tokens=20),
            )

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions()))
    agent = OpenRouterReceptionist(api_key="test", prompts_dir=prompts_dir, client=fake_client)
    turn = handle_turn(
        store=store,
        agent=agent,
        user_text="Sure, let's do it on Monday.",
        model="openai/gpt-4o-mini",
    )
    assert any(tc.tool_name == "check_availability" for tc in turn.tool_calls)
    assert "9:00 AM" in turn.assistant_text
    assert "one moment" not in turn.assistant_text.lower()
