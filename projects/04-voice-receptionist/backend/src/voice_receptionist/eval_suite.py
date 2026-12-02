"""Evaluation suite for Voice Receptionist (receptionist-golden-v1)."""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path
from typing import Any

from eval_harness import (
    EvalCase,
    EvalCaseResult,
    EvalRunReport,
    EvalStore,
    PredictionOutput,
    ScorerResult,
    run_eval_suite,
)

from voice_receptionist.agent import (
    MODEL_MAP,
    MockReceptionist,
    OpenRouterReceptionist,
    ReceptionistProtocol,
    handle_turn,
)
from voice_receptionist.config import Settings
from voice_receptionist.store import ReceptionistStore

SUITE_NAME = "receptionist-golden-v1"
_MARKDOWN_RE = re.compile(r"(^|\s)(#{1,6}\s|\*\*|```|\*\s|-\s)")


def load_golden_scenarios(dataset_dir: Path) -> list[EvalCase]:
    raw = json.loads((dataset_dir / "golden_scenarios.json").read_text(encoding="utf-8"))
    return [
        EvalCase(
            case_id=str(item["case_id"]),
            input_ref=json.dumps(
                {
                    "name": item["name"],
                    "seed_bookings": item.get("seed_bookings", []),
                    "turns": item["turns"],
                }
            ),
            expected={
                "required_tools": list(item.get("required_tools", [])),
                "expected_booked_count": int(item.get("expected_booked_count", 0)),
                "expected_escalation_count": int(item.get("expected_escalation_count", 0)),
                "expected_reply_terms": list(item.get("expected_reply_terms", [])),
            },
            tags=[str(item["name"])],
        )
        for item in raw
    ]


def score_dialog_outcome(expected: dict[str, Any], predicted: dict[str, Any]) -> ScorerResult:
    req_tools = set(str(t) for t in expected.get("required_tools", []))
    called_tools = set(str(t) for t in predicted.get("tools_called", []))
    if req_tools:
        tool_accuracy = len(req_tools & called_tools) / len(req_tools)
    else:
        tool_accuracy = 1.0

    exp_booked = int(expected.get("expected_booked_count", 0))
    exp_esc = int(expected.get("expected_escalation_count", 0))
    act_booked = int(predicted.get("booked_count", 0))
    act_esc = int(predicted.get("escalation_count", 0))

    booked_ok = 1.0 if act_booked == exp_booked else 0.0
    esc_ok = 1.0 if act_esc == exp_esc else 0.0
    state_accuracy = 0.5 * booked_ok + 0.5 * esc_ok

    reply = str(predicted.get("final_reply", ""))
    reply_lower = reply.lower()
    exp_terms = [str(t).lower() for t in expected.get("expected_reply_terms", [])]
    if exp_terms:
        term_hits = sum(1 for t in exp_terms if t in reply_lower) / len(exp_terms)
    else:
        term_hits = 1.0 if reply.strip() else 0.0

    no_md = not bool(_MARKDOWN_RE.search(reply))
    concise = 10 <= len(reply) <= 500
    voice_conciseness = 1.0 if (no_md and concise) else (0.5 if no_md or concise else 0.0)

    score = (
        0.35 * tool_accuracy
        + 0.35 * state_accuracy
        + 0.20 * term_hits
        + 0.10 * voice_conciseness
    )
    rounded_score = round(score, 4)
    passed = rounded_score >= 0.80 and state_accuracy == 1.0 and tool_accuracy == 1.0
    return ScorerResult(
        score=rounded_score,
        passed=passed,
        field_scores={
            "tool_accuracy": round(tool_accuracy, 4),
            "state_accuracy": round(state_accuracy, 4),
            "escalation_accuracy": esc_ok,
            "voice_conciseness": voice_conciseness,
        },
    )


def _compute_extra_metrics(results: list[EvalCaseResult]) -> dict[str, float]:
    if not results:
        return {}
    mapping = [
        ("mean_tool_accuracy", "tool_accuracy"),
        ("mean_state_accuracy", "state_accuracy"),
        ("escalation_accuracy", "escalation_accuracy"),
        ("voice_conciseness", "voice_conciseness"),
    ]
    out: dict[str, float] = {}
    for out_k, field_k in mapping:
        vals = [r.field_scores[field_k] for r in results if field_k in r.field_scores]
        if vals:
            out[out_k] = round(sum(vals) / len(vals), 4)
    return out


def run_receptionist_eval(
    settings: Settings,
    *,
    model: str,
    mode: str = "mock",
    max_cost_usd: float | None = None,
    prompt_version: str = "receptionist_v1",
) -> EvalRunReport:
    if mode not in ("mock", "live"):
        raise ValueError(f"Unsupported mode: {mode}")
    if mode == "live" and not settings.openrouter_api_key:
        raise ValueError("OPENROUTER_API_KEY is required for live mode")

    cases = load_golden_scenarios(settings.dataset_dir)
    budget = settings.eval_max_cost_usd if max_cost_usd is None else max_cost_usd

    if model not in MODEL_MAP:
        raise ValueError(f"Unsupported model '{model}'. Allowed: {', '.join(MODEL_MAP)}.")

    agent: ReceptionistProtocol
    if mode == "live":
        live_agent = OpenRouterReceptionist(
            api_key=settings.openrouter_api_key,
            prompts_dir=settings.prompts_dir,
        )
        live_agent._load_prompt(prompt_version)
        agent = live_agent
    else:
        agent = MockReceptionist()

    spent_usd = 0.0

    def predictor(case: EvalCase) -> PredictionOutput:
        nonlocal spent_usd
        spec = json.loads(str(case.input_ref))
        with tempfile.TemporaryDirectory(prefix="vr_eval_", ignore_cleanup_errors=True) as tmp_dir:
            ephemeral_store = ReceptionistStore(Path(tmp_dir) / "scenario.db")
            seed_codes: list[str] = []
            for sb in spec.get("seed_bookings", []):
                appt = ephemeral_store.create_appointment(
                    patient_name=sb["patient_name"],
                    phone=sb["phone"],
                    date=sb["date"],
                    time_slot=sb["time_slot"],
                    service_type=sb["service_type"],
                )
                seed_codes.append(appt.confirmation_code)

            call_id: str | None = None
            tools_called: list[str] = []
            total_lat = 0
            total_pt = 0
            total_ct = 0
            total_cost = 0.0
            final_reply = ""

            for raw_turn in spec["turns"]:
                turn_text = str(raw_turn)
                for i, code in enumerate(seed_codes):
                    turn_text = turn_text.replace(f"{{SEED_CODE_{i}}}", code)
                rem = 0.05 if budget is None else min(0.05, max(0.0, budget - spent_usd))
                tr = handle_turn(
                    store=ephemeral_store,
                    agent=agent,
                    user_text=turn_text,
                    model=model,
                    call_id=call_id,
                    max_cost_usd=rem,
                    prompt_version=prompt_version,
                )
                call_id = tr.call_id
                tools_called.extend(tc.tool_name for tc in tr.tool_calls)
                total_lat += tr.latency_ms
                total_pt += tr.prompt_tokens
                total_ct += tr.completion_tokens
                total_cost += tr.cost_usd
                spent_usd += tr.cost_usd
                final_reply = tr.assistant_text

            booked_n = len(ephemeral_store.list_appointments(include_cancelled=False))
            esc_n = len(ephemeral_store.list_escalations())
            return PredictionOutput(
                predicted={
                    "tools_called": tools_called,
                    "booked_count": booked_n,
                    "escalation_count": esc_n,
                    "final_reply": final_reply,
                },
                latency_ms=total_lat,
                prompt_tokens=total_pt,
                completion_tokens=total_ct,
                cost_usd=total_cost,
            )

    def scorer(case: EvalCase, prediction: PredictionOutput) -> ScorerResult:
        return score_dialog_outcome(case.expected, prediction.predicted)

    report = run_eval_suite(
        suite_name=SUITE_NAME,
        cases=cases,
        predictor=predictor,
        scorer=scorer,
        model=model,
        prompt_version=prompt_version,
        mode=mode,  # type: ignore[arg-type]
        max_cost_usd=budget,
        extra_metrics_fn=_compute_extra_metrics,
    )
    EvalStore(settings.db_path).save_run(report)
    return report
