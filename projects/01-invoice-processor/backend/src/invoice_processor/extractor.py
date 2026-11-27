"""Invoice extraction clients (OpenRouter multimodal and offline mock)."""

import base64
import json
from pathlib import Path
import re
import time
from typing import Any, Protocol

from openai import BadRequestError, OpenAI
from pydantic import BaseModel, ValidationError

from invoice_processor.models import (
    ExtractionResult,
    FieldConfidences,
    InvoiceData,
    LineItem,
    ModelInfo,
)
from invoice_processor.validator import validate_invoice

SUPPORTED_MODELS: list[ModelInfo] = [
    ModelInfo(
        id="google/gemini-2.5-flash",
        label="Gemini 2.5 Flash",
        prompt_per_1m_usd=0.30,
        completion_per_1m_usd=2.50,
    ),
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
]

_MODEL_MAP: dict[str, ModelInfo] = {m.id: m for m in SUPPORTED_MODELS}


class ExtractionError(Exception):
    """Raised when model extraction fails or returns unparseable output."""


class ExtractorProtocol(Protocol):
    """Protocol implemented by both live OpenRouter and offline mock extractors."""

    def extract(
        self,
        page_png_bytes: list[bytes],
        *,
        model: str,
        prompt_version: str = "v1",
        filename: str = "",
    ) -> ExtractionResult: ...


class _ExtractionEnvelope(BaseModel):
    data: InvoiceData
    confidences: FieldConfidences


_STRICT_RESPONSE_FORMAT: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "invoice_extraction",
        "strict": True,
        "schema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["data", "confidences"],
            "properties": {
                "data": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": [
                        "vendor_name",
                        "invoice_number",
                        "invoice_date",
                        "due_date",
                        "currency",
                        "line_items",
                        "subtotal",
                        "tax",
                        "tax_rate",
                        "total",
                    ],
                    "properties": {
                        "vendor_name": {"type": ["string", "null"]},
                        "invoice_number": {"type": ["string", "null"]},
                        "invoice_date": {"type": ["string", "null"]},
                        "due_date": {"type": ["string", "null"]},
                        "currency": {"type": ["string", "null"]},
                        "line_items": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "additionalProperties": False,
                                "required": [
                                    "description",
                                    "quantity",
                                    "unit_price",
                                    "amount",
                                ],
                                "properties": {
                                    "description": {"type": "string"},
                                    "quantity": {"type": ["number", "null"]},
                                    "unit_price": {"type": ["number", "null"]},
                                    "amount": {"type": "number"},
                                },
                            },
                        },
                        "subtotal": {"type": ["number", "null"]},
                        "tax": {"type": ["number", "null"]},
                        "tax_rate": {"type": ["number", "null"]},
                        "total": {"type": ["number", "null"]},
                    },
                },
                "confidences": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": [
                        "vendor_name",
                        "invoice_number",
                        "invoice_date",
                        "due_date",
                        "currency",
                        "subtotal",
                        "tax",
                        "tax_rate",
                        "total",
                        "line_items",
                    ],
                    "properties": {
                        "vendor_name": {"type": "number"},
                        "invoice_number": {"type": "number"},
                        "invoice_date": {"type": "number"},
                        "due_date": {"type": "number"},
                        "currency": {"type": "number"},
                        "subtotal": {"type": "number"},
                        "tax": {"type": "number"},
                        "tax_rate": {"type": "number"},
                        "total": {"type": "number"},
                        "line_items": {"type": "number"},
                    },
                },
            },
        },
    },
}


def compute_cost_usd(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    reported_cost: float | None = None,
) -> float:
    """Return provider-reported cost or compute USD cost from model pricing."""
    if reported_cost is not None:
        return float(reported_cost)
    info = _MODEL_MAP.get(model)
    if info is None:
        return 0.0
    return (
        (prompt_tokens / 1_000_000.0) * info.prompt_per_1m_usd
        + (completion_tokens / 1_000_000.0) * info.completion_per_1m_usd
    )


def _strip_json_fences(raw_text: str) -> str:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:[a-zA-Z0-9_-]+)?\s*\r?\n?", "", text, count=1, flags=re.IGNORECASE)
        text = re.sub(r"\r?\n?```\s*$", "", text, count=1)
        text = text.strip()
    if not text.startswith("{"):
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    return text


def parse_extraction_json(raw_text: str) -> tuple[InvoiceData, FieldConfidences]:
    """Parse raw model text (plain or fenced JSON) into validated Pydantic schemas."""
    cleaned = _strip_json_fences(raw_text)
    payload = json.loads(cleaned)
    envelope = _ExtractionEnvelope.model_validate(payload)
    return envelope.data, envelope.confidences


def _extract_usage_metrics(response: Any, model: str) -> tuple[int, int, float]:
    usage = getattr(response, "usage", None)
    if usage is None:
        return 0, 0, 0.0
    prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
    completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
    reported_cost = getattr(usage, "cost", None)
    if reported_cost is None:
        extra = getattr(usage, "model_extra", None) or {}
        if isinstance(extra, dict):
            reported_cost = extra.get("cost")
    cost_usd = compute_cost_usd(
        model,
        prompt_tokens,
        completion_tokens,
        float(reported_cost) if reported_cost is not None else None,
    )
    return prompt_tokens, completion_tokens, cost_usd


class OpenRouterExtractor:
    """Multimodal invoice extractor calling OpenRouter via the OpenAI SDK."""

    def __init__(
        self,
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
                raise ExtractionError(
                    "OPENROUTER_API_KEY is not configured. Set it in .env before live extraction."
                )
            self._client = OpenAI(
                base_url="https://openrouter.ai/api/v1",
                api_key=self.api_key,
            )
        return self._client

    def _load_prompt(self, prompt_version: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", prompt_version):
            raise ExtractionError(f"Invalid prompt_version '{prompt_version}'.")
        prompt_path = self.prompts_dir / f"{prompt_version}.txt"
        if not prompt_path.exists():
            raise ExtractionError(f"Prompt version '{prompt_version}' not found.")
        return prompt_path.read_text(encoding="utf-8").strip()

    def _call_model(
        self, client: Any, model: str, messages: list[dict[str, Any]]
    ) -> Any:
        try:
            return client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=0.0,
                response_format=_STRICT_RESPONSE_FORMAT,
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

    def extract(
        self,
        page_png_bytes: list[bytes],
        *,
        model: str,
        prompt_version: str = "v1",
        filename: str = "",
    ) -> ExtractionResult:
        if model not in _MODEL_MAP:
            raise ExtractionError(
                f"Unsupported model '{model}'. Allowed: {', '.join(_MODEL_MAP)}."
            )
        if not page_png_bytes:
            raise ExtractionError("No rendered invoice pages provided for extraction.")

        prompt_text = self._load_prompt(prompt_version)
        client = self._get_client()

        user_content: list[dict[str, Any]] = [
            {
                "type": "text",
                "text": f"{prompt_text}\n\nReturn JSON only.",
            }
        ]
        for png in page_png_bytes:
            b64 = base64.b64encode(png).decode("ascii")
            user_content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{b64}"},
                }
            )

        messages: list[dict[str, Any]] = [{"role": "user", "content": user_content}]
        started = time.perf_counter()
        total_prompt_tokens = 0
        total_completion_tokens = 0
        total_cost_usd = 0.0
        last_error: Exception | None = None

        for attempt in range(2):
            try:
                response = self._call_model(client, model, messages)
            except Exception as exc:
                raise ExtractionError(
                    f"OpenRouter request failed: {type(exc).__name__}: {exc}"
                ) from exc

            pt, ct, cost = _extract_usage_metrics(response, model)
            total_prompt_tokens += pt
            total_completion_tokens += ct
            total_cost_usd += cost

            raw_text = ""
            if getattr(response, "choices", None):
                msg = response.choices[0].message
                raw_text = getattr(msg, "content", "") or ""
                if isinstance(raw_text, list):
                    raw_text = "".join(
                        part.get("text", "")
                        for part in raw_text
                        if isinstance(part, dict)
                    )

            try:
                data, confidences = parse_extraction_json(raw_text)
                issues, status = validate_invoice(data, confidences)
                latency_ms = int((time.perf_counter() - started) * 1000)
                return ExtractionResult(
                    data=data,
                    confidences=confidences,
                    issues=issues,
                    status=status,
                    model=model,
                    prompt_version=prompt_version,
                    latency_ms=latency_ms,
                    prompt_tokens=total_prompt_tokens,
                    completion_tokens=total_completion_tokens,
                    cost_usd=total_cost_usd,
                )
            except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                last_error = exc
                if attempt == 0:
                    messages.append({"role": "assistant", "content": raw_text})
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                "Your previous output was not valid JSON matching the schema "
                                f"({exc}). Return ONLY the corrected JSON object."
                            ),
                        }
                    )

        raise ExtractionError(
            f"Model returned invalid invoice JSON after retry: {last_error}"
        )


class MockExtractor:
    """Deterministic zero-cost extractor for tests and offline evaluation demos."""

    def __init__(self, dataset_dir: Path | None = None) -> None:
        self.dataset_dir = dataset_dir

    def _load_golden_mock(self, filename: str) -> tuple[InvoiceData, FieldConfidences] | None:
        if self.dataset_dir is None or not filename:
            return None
        stem = Path(filename).stem
        label_path = self.dataset_dir / "labels" / f"{stem}.json"
        if not label_path.exists():
            return None
        raw = json.loads(label_path.read_text(encoding="utf-8"))
        data = InvoiceData.model_validate(raw["data"])
        conf = FieldConfidences(
            vendor_name=0.97,
            invoice_number=0.42 if data.invoice_number is None else 0.96,
            invoice_date=0.96,
            due_date=0.95,
            currency=0.98,
            subtotal=0.96,
            tax=0.96,
            total=0.97,
            line_items=0.95,
        )
        return data, conf

    def extract(
        self,
        page_png_bytes: list[bytes],
        *,
        model: str,
        prompt_version: str = "v1",
        filename: str = "",
    ) -> ExtractionResult:
        if model not in _MODEL_MAP:
            raise ExtractionError(f"Unsupported model '{model}'.")

        loaded = self._load_golden_mock(filename)
        if loaded is not None:
            data, conf = loaded
        else:
            data = InvoiceData(
                vendor_name="Sample Cloud Services",
                invoice_number="INV-2026-001",
                invoice_date="2026-11-15",
                due_date="2026-12-15",
                currency="USD",
                line_items=[
                    LineItem(
                        description="Platform Subscription",
                        quantity=1.0,
                        unit_price=200.0,
                        amount=200.0,
                    ),
                    LineItem(
                        description="Support Retainer",
                        quantity=2.0,
                        unit_price=50.0,
                        amount=100.0,
                    ),
                ],
                subtotal=300.0,
                tax=30.0,
                total=330.0,
            )
            conf = FieldConfidences(
                vendor_name=0.97,
                invoice_number=0.96,
                invoice_date=0.96,
                due_date=0.94,
                currency=0.99,
                subtotal=0.97,
                tax=0.95,
                total=0.98,
                line_items=0.95,
            )

        issues, status = validate_invoice(data, conf)
        return ExtractionResult(
            data=data,
            confidences=conf,
            issues=issues,
            status=status,
            model=model,
            prompt_version=prompt_version,
            latency_ms=18,
            prompt_tokens=0,
            completion_tokens=0,
            cost_usd=0.0,
        )
