"""In-depth edge-case test suite for Build 4 (Voice Receptionist)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from fastapi.testclient import TestClient
import pytest

from voice_receptionist import tts as tts_module
from voice_receptionist.agent import (
    MAX_TOOL_CALLS_PER_TURN,
    OpenRouterReceptionist,
    ReceptionistError,
    handle_turn,
)
from voice_receptionist.api import create_app
from voice_receptionist.config import Settings
from voice_receptionist.models import TurnRecord, TurnRequest
from voice_receptionist.store import ReceptionistStore
from voice_receptionist.tools import STANDARD_SLOTS, execute_tool


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        openrouter_api_key="",
        default_model="openai/gpt-4o-mini",
        db_path=tmp_path / "edge.db",
        dataset_dir=Path(__file__).resolve().parents[2] / "dataset",
        prompts_dir=Path(__file__).resolve().parents[1] / "prompts",
        frontend_dist_dir=tmp_path / "dist",
        eval_max_cost_usd=0.25,
    )


# ---------------------------------------------------------------------------
# 1. Tools & SQLite Calendar Edge Cases
# ---------------------------------------------------------------------------

def test_book_appointment_rejects_null_fields_and_short_phones(tmp_path: Path) -> None:
    store = ReceptionistStore(tmp_path / "clinic.db")

    # JSON null -> Python None must not coerce to "None"
    res_null = execute_tool(
        store,
        "call_1",
        "book_appointment",
        {
            "patient_name": None,
            "phone": None,
            "date": "2026-12-07",
            "time_slot": "09:00",
            "service_type": None,
        },
    )
    assert res_null["ok"] is False
    assert store.list_appointments() == []

    # Non-digit / short phones must be rejected
    for bad_phone in ("89658", "abc-def-ghij", "   ", "123456"):
        res = execute_tool(
            store,
            "call_1",
            "book_appointment",
            {
                "patient_name": "Shemar",
                "phone": bad_phone,
                "date": "2026-12-07",
                "time_slot": "09:00",
                "service_type": "cleaning",
            },
        )
        assert res["ok"] is False

    # Formatted 10-digit phone with parentheses must succeed
    ok_res = execute_tool(
        store,
        "call_1",
        "book_appointment",
        {
            "patient_name": "Shemar",
            "phone": "(876) 555-0199",
            "date": "2026-12-07",
            "time_slot": "09:00",
            "service_type": "cleaning",
        },
    )
    assert ok_res["ok"] is True


@pytest.mark.parametrize(
    "bad_date",
    ["12/07/2026", "2026-02-30", "", "not-a-date", "2026-12-05", "2026-12-06"],
)
def test_check_availability_rejects_invalid_and_weekend_dates(tmp_path: Path, bad_date: str) -> None:
    store = ReceptionistStore(tmp_path / "clinic.db")
    res = execute_tool(store, "call_1", "check_availability", {"date": bad_date})
    assert res["ok"] is False
    assert res["open_slots"] == []


@pytest.mark.parametrize("bad_slot", ["08:00", "12:00", "17:00", "09:30", "9am", ""])
def test_book_appointment_rejects_invalid_time_slots(tmp_path: Path, bad_slot: str) -> None:
    store = ReceptionistStore(tmp_path / "clinic.db")
    res = execute_tool(
        store,
        "call_1",
        "book_appointment",
        {
            "patient_name": "Maya",
            "phone": "876-555-0199",
            "date": "2026-12-07",
            "time_slot": bad_slot,
            "service_type": "cleaning",
        },
    )
    assert res["ok"] is False


def test_full_day_saturation_and_slot_reopening(tmp_path: Path) -> None:
    store = ReceptionistStore(tmp_path / "clinic.db")
    codes: list[str] = []
    for i, slot in enumerate(STANDARD_SLOTS):
        r = execute_tool(
            store,
            f"call_{i}",
            "book_appointment",
            {
                "patient_name": f"Patient {i}",
                "phone": f"876-555-010{i}",
                "date": "2026-12-07",
                "time_slot": slot,
                "service_type": "checkup",
            },
        )
        assert r["ok"] is True
        codes.append(r["appointment"]["confirmation_code"])

    full = execute_tool(store, "call_x", "check_availability", {"date": "2026-12-07"})
    assert full["ok"] is True
    assert full["open_slots"] == []

    # Cancel 11:00 slot (index 2) and confirm it reopens and can be re-booked
    canc = execute_tool(store, "call_x", "cancel_appointment", {"confirmation_code": codes[2].lower()})
    assert canc["ok"] is True
    # Double-cancel must fail
    canc2 = execute_tool(store, "call_x", "cancel_appointment", {"confirmation_code": codes[2]})
    assert canc2["ok"] is False

    reopened = execute_tool(store, "call_x", "check_availability", {"date": "2026-12-07"})
    assert reopened["open_slots"] == ["11:00"]

    rebook = execute_tool(
        store,
        "call_y",
        "book_appointment",
        {
            "patient_name": "New Patient",
            "phone": "876-555-0999",
            "date": "2026-12-07",
            "time_slot": "11:00",
            "service_type": "cleaning",
        },
    )
    assert rebook["ok"] is True


def test_reschedule_conflict_preserves_original_booking(tmp_path: Path) -> None:
    store = ReceptionistStore(tmp_path / "clinic.db")
    b1 = store.create_appointment(
        patient_name="A", phone="876-555-0101", date="2026-12-07", time_slot="09:00", service_type="cleaning"
    )
    store.create_appointment(
        patient_name="B", phone="876-555-0102", date="2026-12-07", time_slot="10:00", service_type="cleaning"
    )

    conflict = execute_tool(
        store,
        "call_1",
        "reschedule_appointment",
        {"confirmation_code": b1.confirmation_code, "new_date": "2026-12-07", "new_time_slot": "10:00"},
    )
    assert conflict["ok"] is False

    # Original booking must remain intact at 09:00
    active = {a.confirmation_code: a for a in store.list_appointments(include_cancelled=False)}
    assert active[b1.confirmation_code].time_slot == "09:00"


def test_faq_and_escalation_edge_inputs(tmp_path: Path) -> None:
    store = ReceptionistStore(tmp_path / "clinic.db")
    assert execute_tool(store, "c", "lookup_clinic_faq", {"topic": ""})["ok"] is False
    assert execute_tool(store, "c", "lookup_clinic_faq", {"topic": "in"})["ok"] is False
    assert execute_tool(store, "c", "lookup_clinic_faq", {"topic": "root canal surgery"})["ok"] is False
    assert execute_tool(store, "c", "lookup_clinic_faq", {"topic": "cancellation policy"})["ok"] is True

    esc = execute_tool(
        store,
        "c",
        "escalate_to_human",
        {"caller_name": None, "callback_phone": None, "reason": None, "urgency": "CRITICAL"},
    )
    assert esc["ok"] is True
    assert esc["escalation"]["urgency"] == "medium"
    assert esc["escalation"]["caller_name"] == "Unknown caller"


# ---------------------------------------------------------------------------
# 2. Agent Guardrails & LLM Failure Edge Cases
# ---------------------------------------------------------------------------

def test_openrouter_prior_cost_aborts_before_calling_llm(tmp_path: Path) -> None:
    prompts_dir = Path(__file__).resolve().parents[1] / "prompts"
    store = ReceptionistStore(tmp_path / "clinic.db")
    called = False

    class _FailIfCalled:
        def create(self, **kwargs):
            nonlocal called
            called = True
            raise AssertionError("LLM should not be called when prior_cost >= max_cost_usd")

    agent = OpenRouterReceptionist(
        api_key="test",
        prompts_dir=prompts_dir,
        client=SimpleNamespace(chat=SimpleNamespace(completions=_FailIfCalled())),
    )
    prior_turn = TurnRecord(
        turn_id="t0",
        call_id="call_budget",
        user_text="hi",
        assistant_text="hello",
        model="openai/gpt-4o-mini",
        cost_usd=0.05,
        created_at="2026-12-04T00:00:00Z",
    )
    out = agent.respond(
        store=store,
        call_id="call_budget",
        history=[prior_turn],
        user_text="Book me tomorrow",
        model="openai/gpt-4o-mini",
        max_cost_usd=0.05,
    )
    assert out.budget_exceeded is True
    assert called is False


def test_openrouter_caps_tool_calls_per_turn_and_rejects_malformed_json(tmp_path: Path) -> None:
    prompts_dir = Path(__file__).resolve().parents[1] / "prompts"
    store = ReceptionistStore(tmp_path / "clinic.db")
    step = 0

    class _BurstToolsClient:
        def create(self, **kwargs):
            nonlocal step
            step += 1
            if step == 1:
                # 6 tool calls in a single response, first one has malformed JSON for escalate_to_human
                tcs = [
                    SimpleNamespace(
                        id="tc_0",
                        function=SimpleNamespace(name="escalate_to_human", arguments="{bad json"),
                    )
                ] + [
                    SimpleNamespace(
                        id=f"tc_{i}",
                        function=SimpleNamespace(name="lookup_clinic_faq", arguments='{"topic": "hours"}'),
                    )
                    for i in range(1, 6)
                ]
                return SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content="", tool_calls=tcs))],
                    usage=SimpleNamespace(prompt_tokens=40, completion_tokens=20),
                )
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="We are open 9 to 5.", tool_calls=[]))],
                usage=SimpleNamespace(prompt_tokens=50, completion_tokens=10),
            )

    agent = OpenRouterReceptionist(
        api_key="test",
        prompts_dir=prompts_dir,
        client=SimpleNamespace(chat=SimpleNamespace(completions=_BurstToolsClient())),
    )
    turn = handle_turn(
        store=store,
        agent=agent,
        user_text="Check everything",
        model="openai/gpt-4o-mini",
    )
    assert len(turn.tool_calls) == MAX_TOOL_CALLS_PER_TURN
    assert turn.tool_calls[0].result["ok"] is False
    # Malformed JSON must NEVER insert a bogus escalation ticket into SQLite
    assert store.list_escalations() == []


def test_openrouter_empty_choices_and_prompt_path_traversal(tmp_path: Path) -> None:
    prompts_dir = Path(__file__).resolve().parents[1] / "prompts"
    store = ReceptionistStore(tmp_path / "clinic.db")

    class _EmptyChoices:
        def create(self, **kwargs):
            return SimpleNamespace(choices=[], usage=None)

    agent = OpenRouterReceptionist(
        api_key="test",
        prompts_dir=prompts_dir,
        client=SimpleNamespace(chat=SimpleNamespace(completions=_EmptyChoices())),
    )
    with pytest.raises(ReceptionistError):
        agent._load_prompt("../secrets")
    with pytest.raises(ReceptionistError):
        agent.respond(
            store=store,
            call_id="c1",
            history=[],
            user_text="hi",
            model="openai/gpt-4o-mini",
        )


def test_openrouter_stall_nudge_stops_after_one_retry(tmp_path: Path) -> None:
    prompts_dir = Path(__file__).resolve().parents[1] / "prompts"
    store = ReceptionistStore(tmp_path / "clinic.db")
    calls = 0

    class _AlwaysStall:
        def create(self, **kwargs):
            nonlocal calls
            calls += 1
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="One moment, please.", tool_calls=[])
                    )
                ],
                usage=SimpleNamespace(prompt_tokens=20, completion_tokens=5),
            )

    agent = OpenRouterReceptionist(
        api_key="test",
        prompts_dir=prompts_dir,
        client=SimpleNamespace(chat=SimpleNamespace(completions=_AlwaysStall())),
    )
    out = agent.respond(
        store=store,
        call_id="c1",
        history=[],
        user_text="Check Monday",
        model="openai/gpt-4o-mini",
    )
    assert calls == 2  # initial + 1 nudge, never loops forever
    assert out.assistant_text == "One moment, please."


def test_turn_request_strips_whitespace_call_id_and_rejects_oversized_text() -> None:
    with pytest.raises(ValueError):
        TurnRequest(user_text="a" * 1001)
    req = TurnRequest(call_id="   ", user_text="hello")
    assert req.call_id is None


# ---------------------------------------------------------------------------
# 3. API & TTS Error Handling Edge Cases
# ---------------------------------------------------------------------------

def test_api_error_status_codes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = TestClient(create_app(_make_settings(tmp_path)))

    assert client.post("/api/calls/turn", json={"user_text": "hi", "model": "bad/model"}).status_code == 400
    assert client.post("/api/calls/turn", json={"user_text": "   "}).status_code == 422
    assert client.get("/api/calls/does-not-exist").status_code == 404
    assert client.delete("/api/calls/does-not-exist").status_code == 404
    assert client.delete("/api/appointments/HV-000000").status_code == 404
    assert client.post("/api/evals/runs", json={"mode": "live"}).status_code == 400
    assert client.get("/api/evals/compare?baseline=a&candidate=b").status_code == 404
    assert client.post("/api/tts", json={"text": "   "}).status_code == 422

    async def _fail_tts(text: str, voice: str = tts_module.DEFAULT_VOICE) -> bytes:
        raise tts_module.TTSError("upstream down")

    monkeypatch.setattr(tts_module, "synthesize_speech_mp3", _fail_tts)
    assert client.post("/api/tts", json={"text": "Hello"}).status_code == 502
