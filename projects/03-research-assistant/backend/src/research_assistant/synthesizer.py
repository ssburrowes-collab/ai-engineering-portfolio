"""Grounded report synthesizer and deterministic citation verifier."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Protocol

from openai import BadRequestError, OpenAI
from pydantic import BaseModel, Field, ValidationError

from research_assistant.models import FetchedSource, ReportSection, VerifiedCitation
from research_assistant.planner import MODEL_MAP, compute_cost_usd

_BRACKET_RE = re.compile(r"\[(\d+)\]")

_SYNTH_SCHEMA: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "research_brief",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "executive_summary": {"type": "string"},
                "sections": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "heading": {"type": "string"},
                            "body": {"type": "string"},
                        },
                        "required": ["heading", "body"],
                        "additionalProperties": False,
                    },
                },
                "findings": {"type": "array", "items": {"type": "string"}},
                "evidence_gaps": {"type": "array", "items": {"type": "string"}},
                "cited_source_ids": {"type": "array", "items": {"type": "string"}},
                "insufficient_evidence": {"type": "boolean"},
            },
            "required": [
                "executive_summary",
                "sections",
                "findings",
                "evidence_gaps",
                "cited_source_ids",
                "insufficient_evidence",
            ],
            "additionalProperties": False,
        },
    },
}


class SynthesisError(RuntimeError):
    """Raised when report synthesis fails."""


class _SynthPayload(BaseModel):
    executive_summary: str
    sections: list[ReportSection] = Field(default_factory=list)
    findings: list[str] = Field(default_factory=list)
    evidence_gaps: list[str] = Field(default_factory=list)
    cited_source_ids: list[str] = Field(default_factory=list)
    insufficient_evidence: bool = False


class SynthOutput(BaseModel):
    executive_summary: str
    sections: list[ReportSection] = Field(default_factory=list)
    findings: list[str] = Field(default_factory=list)
    evidence_gaps: list[str] = Field(default_factory=list)
    cited_source_ids: list[str] = Field(default_factory=list)
    insufficient_evidence: bool = False
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0


class SynthesizerProtocol(Protocol):
    def synthesize(
        self,
        topic: str,
        sources: list[FetchedSource],
        *,
        model: str,
        prompt_version: str = "synth_v1",
    ) -> SynthOutput: ...


def verify_report_citations(
    *,
    executive_summary: str,
    sections: list[ReportSection],
    findings: list[str],
    cited_source_ids: list[str],
    sources: list[FetchedSource],
) -> tuple[list[VerifiedCitation], list[str]]:
    """Verify inline [n] markers and cited_source_ids against fetched sources."""
    by_index = {s.index: s for s in sources}
    by_id = {s.source_id: s for s in sources}

    all_text = "\n".join(
        [executive_summary, *(f"{sec.heading}\n{sec.body}" for sec in sections), *findings]
    )
    bracket_indices = [int(m.group(1)) for m in _BRACKET_RE.finditer(all_text)]

    verified_map: dict[int, VerifiedCitation] = {}
    unverified: list[str] = []

    for idx in bracket_indices:
        src = by_index.get(idx)
        if src is None:
            tag = f"[{idx}]"
            if tag not in unverified:
                unverified.append(tag)
        elif idx not in verified_map:
            verified_map[idx] = VerifiedCitation(
                index=src.index,
                source_id=src.source_id,
                title=src.title,
                url=src.url,
                excerpt=src.snippet[:240],
            )

    for sid in cited_source_ids:
        src = by_id.get(sid)
        if src is None:
            if sid not in unverified:
                unverified.append(sid)
        elif src.index not in verified_map:
            verified_map[src.index] = VerifiedCitation(
                index=src.index,
                source_id=src.source_id,
                title=src.title,
                url=src.url,
                excerpt=src.snippet[:240],
            )

    citations = [verified_map[k] for k in sorted(verified_map)]
    return citations, unverified


class MockSynthesizer:
    """Deterministic offline synthesizer for tests and mock mode."""

    def synthesize(
        self,
        topic: str,
        sources: list[FetchedSource],
        *,
        model: str,
        prompt_version: str = "synth_v1",
    ) -> SynthOutput:
        _ = (model, prompt_version)
        if not sources:
            return SynthOutput(
                executive_summary=f"Insufficient evidence in available sources to answer: {topic}.",
                sections=[],
                findings=[],
                evidence_gaps=[f"No matching sources found for '{topic}'."],
                cited_source_ids=[],
                insufficient_evidence=True,
            )

        summary_parts: list[str] = []
        sections: list[ReportSection] = []
        findings: list[str] = []
        cited_ids: list[str] = []
        for src in sources:
            first_sent = src.content.replace("\n", " ").strip()[:220]
            summary_parts.append(f"{first_sent} [{src.index}].")
            sections.append(
                ReportSection(
                    heading=src.title,
                    body=f"{src.content[:350].strip()} [{src.index}].",
                )
            )
            findings.append(f"{src.title}: {first_sent} [{src.index}].")
            cited_ids.append(src.source_id)

        return SynthOutput(
            executive_summary=" ".join(summary_parts[:2]),
            sections=sections,
            findings=findings,
            evidence_gaps=[],
            cited_source_ids=cited_ids,
            insufficient_evidence=False,
        )


class OpenRouterSynthesizer:
    """Live OpenRouter synthesizer with json_schema -> json_object fallback and 1 retry."""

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
                raise SynthesisError("OPENROUTER_API_KEY is not configured.")
            self._client = OpenAI(
                base_url="https://openrouter.ai/api/v1",
                api_key=self.api_key,
            )
        return self._client

    def _load_prompt(self, prompt_version: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", prompt_version):
            raise SynthesisError(f"Invalid prompt_version '{prompt_version}'.")
        path = self.prompts_dir / f"{prompt_version}.txt"
        if not path.exists():
            raise SynthesisError(f"Prompt version '{prompt_version}' not found.")
        return path.read_text(encoding="utf-8").strip()

    def _call_model(self, client: Any, model: str, messages: list[dict[str, Any]]) -> Any:
        try:
            return client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=0.0,
                response_format=_SYNTH_SCHEMA,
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

    def synthesize(
        self,
        topic: str,
        sources: list[FetchedSource],
        *,
        model: str,
        prompt_version: str = "synth_v1",
    ) -> SynthOutput:
        if model not in MODEL_MAP:
            raise SynthesisError(f"Unsupported model '{model}'. Allowed: {', '.join(MODEL_MAP)}.")
        system_prompt = self._load_prompt(prompt_version)
        client = self._get_client()

        source_blocks = [
            f"[{s.index}] source_id={s.source_id} | title={s.title} | url={s.url}\n{s.content}"
            for s in sources
        ]
        user_content = f"Research Topic: {topic}\n\nSources:\n" + "\n\n---\n\n".join(source_blocks)
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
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
                    raise SynthesisError("OpenRouter returned empty choices.")
                raw = (resp.choices[0].message.content or "").strip()
                if raw.startswith("```"):
                    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE | re.DOTALL).strip()
                payload = _SynthPayload.model_validate(json.loads(raw))
                return SynthOutput(
                    executive_summary=payload.executive_summary,
                    sections=payload.sections,
                    findings=payload.findings,
                    evidence_gaps=payload.evidence_gaps,
                    cited_source_ids=payload.cited_source_ids,
                    insufficient_evidence=payload.insufficient_evidence,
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
                raise SynthesisError(f"OpenRouter synthesis failed: {type(exc).__name__}: {exc}") from exc
        raise SynthesisError(f"Synthesizer returned invalid JSON after retry: {last_err}")
