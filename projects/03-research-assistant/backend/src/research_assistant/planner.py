"""Sub-question planner using OpenRouter or deterministic mock fallback."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Protocol

from openai import BadRequestError, OpenAI
from pydantic import BaseModel, Field, ValidationError

from research_assistant.models import ModelInfo

SUPPORTED_CHAT_MODELS: list[ModelInfo] = [
    ModelInfo(
        id="openai/gpt-4o-mini",
        label="GPT-4o Mini",
        prompt_per_1m_usd=0.15,
        completion_per_1m_usd=0.60,
    ),
    ModelInfo(
        id="openai/gpt-4.1-mini",
        label="GPT-4.1 Mini",
        prompt_per_1m_usd=0.40,
        completion_per_1m_usd=1.60,
    ),
    ModelInfo(
        id="google/gemini-2.5-flash-lite",
        label="Gemini 2.5 Flash Lite",
        prompt_per_1m_usd=0.10,
        completion_per_1m_usd=0.40,
    ),
]

MODEL_MAP: dict[str, ModelInfo] = {m.id: m for m in SUPPORTED_CHAT_MODELS}

_PLAN_SCHEMA: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "research_plan",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "subquestions": {
                    "type": "array",
                    "items": {"type": "string"},
                }
            },
            "required": ["subquestions"],
            "additionalProperties": False,
        },
    },
}


class PlanningError(RuntimeError):
    """Raised when planning sub-questions fails."""


class _PlanPayload(BaseModel):
    subquestions: list[str] = Field(default_factory=list)


class PlanOutput(BaseModel):
    subquestions: list[str]
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0


class PlannerProtocol(Protocol):
    def plan(
        self,
        topic: str,
        *,
        max_subquestions: int,
        model: str,
        prompt_version: str = "plan_v1",
    ) -> PlanOutput: ...


def compute_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    info = MODEL_MAP.get(model)
    if info is None:
        return 0.0
    return (
        (prompt_tokens / 1_000_000.0) * info.prompt_per_1m_usd
        + (completion_tokens / 1_000_000.0) * info.completion_per_1m_usd
    )


class MockPlanner:
    """Deterministic offline planner for tests and mock mode."""

    def plan(
        self,
        topic: str,
        *,
        max_subquestions: int,
        model: str,
        prompt_version: str = "plan_v1",
    ) -> PlanOutput:
        _ = (model, prompt_version)
        clean = topic.strip()
        candidates = [
            clean,
            f"{clean} architecture and mechanisms",
            f"{clean} benchmarks costs and tradeoffs",
            f"{clean} limitations and risks",
            f"{clean} implementation best practices",
        ]
        return PlanOutput(subquestions=candidates[: max(1, max_subquestions)])


class OpenRouterPlanner:
    """Live OpenRouter planner with json_schema -> json_object fallback and 1 retry."""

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
                raise PlanningError("OPENROUTER_API_KEY is not configured.")
            self._client = OpenAI(
                base_url="https://openrouter.ai/api/v1",
                api_key=self.api_key,
            )
        return self._client

    def _load_prompt(self, prompt_version: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", prompt_version):
            raise PlanningError(f"Invalid prompt_version '{prompt_version}'.")
        path = self.prompts_dir / f"{prompt_version}.txt"
        if not path.exists():
            raise PlanningError(f"Prompt version '{prompt_version}' not found.")
        return path.read_text(encoding="utf-8").strip()

    def _call_model(self, client: Any, model: str, messages: list[dict[str, Any]]) -> Any:
        try:
            return client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=0.0,
                response_format=_PLAN_SCHEMA,
            )
        except BadRequestError as exc:
            msg = str(exc).lower()
            if "response_format" in msg or "json_schema" in msg:
                return client.chat.completions.create(
                    model=model,
                    messages=messages,
                    temperature=0.0,
                    response_format={"type": "json_object"},
                )
            raise

    def plan(
        self,
        topic: str,
        *,
        max_subquestions: int,
        model: str,
        prompt_version: str = "plan_v1",
    ) -> PlanOutput:
        if model not in MODEL_MAP:
            raise PlanningError(f"Unsupported model '{model}'. Allowed: {', '.join(MODEL_MAP)}.")
        system_prompt = self._load_prompt(prompt_version)
        client = self._get_client()
        messages = [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": f"Topic: {topic}\nMaximum sub-questions: {max_subquestions}",
            },
        ]

        started = time.perf_counter()
        last_err: Exception | None = None
        total_pt = 0
        total_ct = 0
        for attempt in range(2):
            try:
                resp = self._call_model(client, model, messages)
                usage = getattr(resp, "usage", None)
                total_pt += int(getattr(usage, "prompt_tokens", 0) or 0)
                total_ct += int(getattr(usage, "completion_tokens", 0) or 0)
                if not getattr(resp, "choices", None):
                    raise PlanningError("OpenRouter returned empty choices.")
                raw = (resp.choices[0].message.content or "").strip()
                if raw.startswith("```"):
                    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE | re.DOTALL).strip()
                payload = _PlanPayload.model_validate(json.loads(raw))
                subqs = [q.strip() for q in payload.subquestions if q.strip()][:max_subquestions]
                if not subqs:
                    subqs = [topic.strip()]
                return PlanOutput(
                    subquestions=subqs,
                    latency_ms=int((time.perf_counter() - started) * 1000),
                    prompt_tokens=total_pt,
                    completion_tokens=total_ct,
                    cost_usd=compute_cost_usd(model, total_pt, total_ct),
                )
            except (json.JSONDecodeError, ValidationError) as exc:
                last_err = exc
                if attempt == 0:
                    messages.append(
                        {"role": "user", "content": "Return valid JSON matching the exact schema."}
                    )
                    continue
            except Exception as exc:
                raise PlanningError(f"OpenRouter planning failed: {type(exc).__name__}: {exc}") from exc
        raise PlanningError(f"Planner returned invalid JSON after retry: {last_err}")
