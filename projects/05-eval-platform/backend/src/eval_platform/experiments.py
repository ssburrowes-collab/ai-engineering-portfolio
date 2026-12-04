"""Prompt A/B experiment runner (prompt-ab-golden-v1)."""

from __future__ import annotations

import json
import re
import time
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
from openai import OpenAI

from eval_platform.config import Settings
from eval_platform.graders import (
    MODEL_MAP,
    JudgeProtocol,
    MockJudge,
    OpenRouterJudge,
    compute_cost_usd,
    grade_contains_terms,
    grade_json_schema,
)

SUITE_NAME = "prompt-ab-golden-v1"


def load_ab_cases(dataset_dir: Path) -> list[EvalCase]:
    raw = json.loads((dataset_dir / "golden_cases.json").read_text(encoding="utf-8"))
    return [
        EvalCase(
            case_id=str(item["case_id"]),
            input_ref=str(item["ticket"]),
            expected={
                "required_keys": list(item.get("required_keys", [])),
                "expected_priority": str(item["expected_priority"]),
                "expected_owner": str(item["expected_owner"]),
                "required_terms": list(item.get("required_terms", [])),
                "rubric": str(item.get("rubric", "")),
            },
            tags=[str(item["expected_owner"])],
        )
        for item in raw
    ]


def _load_prompt(prompts_dir: Path, prompt_version: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", prompt_version):
        raise ValueError(f"Invalid prompt_version '{prompt_version}'.")
    path = prompts_dir / f"{prompt_version}.txt"
    if not path.exists():
        raise ValueError(f"Prompt version '{prompt_version}' not found.")
    return path.read_text(encoding="utf-8").strip()


def _mock_generate(ticket: str, prompt_version: str) -> str:
    lower = ticket.lower()
    if any(w in lower for w in ("api key", "unauthorized", "suspicious", "tenant-")):
        priority, owner, sla = "urgent", "security", 1
    elif any(w in lower for w in ("503", "500", "pool", "outage")):
        priority, owner, sla = "urgent", "engineering", 2
    elif any(w in lower for w in ("invoice", "charged", "refund", "receipt")):
        priority, owner, sla = "high", "billing", 24
    else:
        priority, owner, sla = "low", "support", 48

    if prompt_version == "v1_naive":
        return f"This looks like a {owner} ticket. Please review: {ticket[:60]}."
    return json.dumps(
        {
            "priority": priority,
            "owner_team": owner,
            "action_required": f"Handle {ticket[:90]}",
            "sla_hours": sla,
        }
    )


def score_ab_prediction(
    expected: dict[str, Any],
    predicted: dict[str, Any],
    judge: JudgeProtocol | None = None,
) -> ScorerResult:
    raw = str(predicted.get("raw_output", ""))
    schema_score, parsed = grade_json_schema(raw, list(expected.get("required_keys", [])))
    term_score = grade_contains_terms(raw, list(expected.get("required_terms", [])))

    priority_ok = (
        1.0
        if str(parsed.get("priority", "")).strip().lower()
        == str(expected.get("expected_priority", "")).lower()
        else 0.0
    )
    owner_ok = (
        1.0
        if str(parsed.get("owner_team", "")).strip().lower()
        == str(expected.get("expected_owner", "")).lower()
        else 0.0
    )
    routing_score = 0.5 * priority_ok + 0.5 * owner_ok

    if "judge_score" in predicted and isinstance(predicted["judge_score"], (int, float)):
        judge_score = float(predicted["judge_score"])
    elif judge is not None:
        j_res = judge.judge(
            question=str(predicted.get("ticket", "")),
            answer=raw,
            rubric=str(expected.get("rubric", "")),
            required_terms=list(expected.get("required_terms", [])),
        )
        judge_score = j_res.score
    else:
        judge_score = term_score

    total = round(0.35 * schema_score + 0.35 * routing_score + 0.20 * term_score + 0.10 * judge_score, 4)
    passed = total >= 0.80 and schema_score == 1.0 and routing_score == 1.0
    return ScorerResult(
        score=total,
        passed=passed,
        field_scores={
            "schema_validity": schema_score,
            "routing_accuracy": routing_score,
            "term_coverage": term_score,
            "rubric_score": judge_score,
        },
    )


def _extra_metrics(results: list[EvalCaseResult]) -> dict[str, float]:
    if not results:
        return {}
    keys = [
        ("schema_validity_rate", "schema_validity"),
        ("routing_accuracy", "routing_accuracy"),
        ("mean_term_coverage", "term_coverage"),
        ("mean_rubric_score", "rubric_score"),
    ]
    out: dict[str, float] = {}
    for out_k, fk in keys:
        vals = [r.field_scores[fk] for r in results if fk in r.field_scores]
        if vals:
            out[out_k] = round(sum(vals) / len(vals), 4)
    return out


def run_prompt_ab_eval(
    settings: Settings,
    *,
    model: str,
    prompt_version: str = "v2_structured",
    mode: str = "mock",
    use_llm_judge: bool = False,
    max_cost_usd: float | None = None,
    client: Any | None = None,
) -> EvalRunReport:
    if mode not in ("mock", "live"):
        raise ValueError(f"Unsupported mode: {mode}")
    if model not in MODEL_MAP:
        raise ValueError(f"Unsupported model '{model}'. Allowed: {', '.join(MODEL_MAP)}.")
    if mode == "live" and not settings.openrouter_api_key and client is None:
        raise ValueError("OPENROUTER_API_KEY is required for live mode")

    system_prompt = _load_prompt(settings.prompts_dir, prompt_version)
    cases = load_ab_cases(settings.dataset_dir)
    budget = settings.eval_max_cost_usd if max_cost_usd is None else max_cost_usd

    owns_client = mode == "live" and client is None
    active_client = (
        OpenAI(base_url="https://openrouter.ai/api/v1", api_key=settings.openrouter_api_key, timeout=20.0)
        if owns_client
        else client
    )
    live_judge: OpenRouterJudge | None = (
        OpenRouterJudge(api_key=settings.openrouter_api_key, model=model, client=active_client)
        if (mode == "live" and use_llm_judge)
        else None
    )
    fallback_judge = MockJudge()

    def predictor(case: EvalCase) -> PredictionOutput:
        ticket = str(case.input_ref)
        started = time.perf_counter()
        if mode == "mock" or active_client is None:
            raw = _mock_generate(ticket, prompt_version)
            return PredictionOutput(
                predicted={"ticket": ticket, "raw_output": raw},
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        resp = active_client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": ticket},
            ],
            temperature=0.0,
        )
        raw = (resp.choices[0].message.content or "").strip() if resp.choices else ""
        usage = getattr(resp, "usage", None)
        pt = int(getattr(usage, "prompt_tokens", 0) or 0)
        ct = int(getattr(usage, "completion_tokens", 0) or 0)
        cost = compute_cost_usd(model, pt, ct)

        predicted_payload: dict[str, Any] = {"ticket": ticket, "raw_output": raw}
        if live_judge is not None:
            j_res = live_judge.judge(
                question=ticket,
                answer=raw,
                rubric=str(case.expected.get("rubric", "")),
                required_terms=list(case.expected.get("required_terms", [])),
            )
            pt += j_res.prompt_tokens
            ct += j_res.completion_tokens
            cost += j_res.cost_usd
            predicted_payload["judge_score"] = j_res.score
            predicted_payload["judge_rationale"] = j_res.rationale

        return PredictionOutput(
            predicted=predicted_payload,
            latency_ms=int((time.perf_counter() - started) * 1000),
            prompt_tokens=pt,
            completion_tokens=ct,
            cost_usd=cost,
        )

    def scorer(case: EvalCase, pred: PredictionOutput) -> ScorerResult:
        return score_ab_prediction(case.expected, pred.predicted, judge=fallback_judge)

    try:
        report = run_eval_suite(
            suite_name=SUITE_NAME,
            cases=cases,
            predictor=predictor,
            scorer=scorer,
            model=model,
            prompt_version=prompt_version,
            mode=mode,  # type: ignore[arg-type]
            max_cost_usd=budget,
            extra_metrics_fn=_extra_metrics,
        )
    finally:
        if owns_client and active_client is not None:
            close_fn = getattr(active_client, "close", None)
            if callable(close_fn):
                close_fn()

    EvalStore(settings.db_path).save_run(report)
    return report
