"""Pluggable deterministic graders and LLM-as-a-Judge rubric grader."""

from __future__ import annotations

import json
import re
from typing import Any, Protocol

from openai import BadRequestError, OpenAI
from pydantic import BaseModel, Field

from eval_platform.models import ModelInfo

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

_JUDGE_SCHEMA: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "rubric_grade",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "score": {"type": "number"},
                "rationale": {"type": "string"},
            },
            "required": ["score", "rationale"],
            "additionalProperties": False,
        },
    },
}


class JudgeResult(BaseModel):
    score: float = Field(ge=0.0, le=1.0)
    rationale: str
    cost_usd: float = 0.0


class JudgeProtocol(Protocol):
    def judge(
        self,
        *,
        question: str,
        answer: str,
        rubric: str,
        required_terms: list[str] | None = None,
    ) -> JudgeResult: ...


def compute_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    info = MODEL_MAP.get(model)
    if info is None:
        return 0.0
    return (
        (prompt_tokens / 1_000_000.0) * info.prompt_per_1m_usd
        + (completion_tokens / 1_000_000.0) * info.completion_per_1m_usd
    )


def strip_code_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE | re.DOTALL).strip()
    return text


def grade_contains_terms(text: str, required_terms: list[str]) -> float:
    if not required_terms:
        return 1.0 if text.strip() else 0.0
    lower = text.lower()
    hits = sum(1 for t in required_terms if t.lower() in lower)
    return round(hits / len(required_terms), 4)


def grade_json_schema(raw: str, required_keys: list[str]) -> tuple[float, dict[str, Any]]:
    cleaned = strip_code_fences(raw)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        return 0.0, {}
    if not isinstance(parsed, dict):
        return 0.0, {}
    if not required_keys:
        return 1.0, parsed
    present = sum(1 for k in required_keys if k in parsed and str(parsed[k]).strip() != "")
    return round(present / len(required_keys), 4), parsed


class MockJudge:
    """Deterministic offline rubric judge for tests and mock mode."""

    def judge(
        self,
        *,
        question: str,
        answer: str,
        rubric: str,
        required_terms: list[str] | None = None,
    ) -> JudgeResult:
        _ = (question, rubric)
        score = grade_contains_terms(answer, required_terms or [])
        return JudgeResult(
            score=score,
            rationale=f"Deterministic term coverage score {score:.2f}.",
            cost_usd=0.0,
        )


class OpenRouterJudge:
    """Live LLM-as-a-Judge rubric grader using OpenRouter."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "openai/gpt-4o-mini",
        client: Any | None = None,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            self._client = OpenAI(
                base_url="https://openrouter.ai/api/v1",
                api_key=self.api_key,
                timeout=20.0,
            )
        return self._client

    def judge(
        self,
        *,
        question: str,
        answer: str,
        rubric: str,
        required_terms: list[str] | None = None,
    ) -> JudgeResult:
        _ = required_terms
        client = self._get_client()
        messages = [
            {
                "role": "system",
                "content": (
                    "You are a strict evaluation judge. Score the candidate answer against the rubric "
                    "from 0.0 (completely wrong) to 1.0 (completely satisfies rubric). "
                    'Return ONLY valid JSON: {"score": number, "rationale": string}.'
                ),
            },
            {
                "role": "user",
                "content": f"Task: {question}\nRubric: {rubric}\nCandidate Answer:\n{answer}",
            },
        ]
        try:
            resp = client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0.0,
                response_format=_JUDGE_SCHEMA,
            )
        except BadRequestError:
            resp = client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0.0,
                response_format={"type": "json_object"},
            )
        usage = getattr(resp, "usage", None)
        pt = int(getattr(usage, "prompt_tokens", 0) or 0)
        ct = int(getattr(usage, "completion_tokens", 0) or 0)
        cost = compute_cost_usd(self.model, pt, ct)
        raw = strip_code_fences(resp.choices[0].message.content or "{}")
        data = json.loads(raw)
        score = max(0.0, min(1.0, float(data.get("score", 0.0))))
        return JudgeResult(
            score=round(score, 4),
            rationale=str(data.get("rationale", "")),
            cost_usd=cost,
        )
