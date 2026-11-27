import json
from pathlib import Path
from types import SimpleNamespace
import httpx
from openai import BadRequestError
import pytest

from invoice_processor.extractor import (
    ExtractionError,
    MockExtractor,
    OpenRouterExtractor,
    compute_cost_usd,
    parse_extraction_json,
)


def _sample_payload(total: float = 137.5) -> str:
    return json.dumps(
        {
            "data": {
                "vendor_name": "Acme Corp",
                "invoice_number": "INV-1",
                "invoice_date": "2026-11-01",
                "due_date": "2026-12-01",
                "currency": "USD",
                "line_items": [
                    {
                        "description": "Service",
                        "quantity": 1,
                        "unit_price": 125.0,
                        "amount": 125.0,
                    }
                ],
                "subtotal": 125.0,
                "tax": 12.5,
                "total": total,
            },
            "confidences": {
                "vendor_name": 0.99,
                "invoice_number": 0.99,
                "invoice_date": 0.98,
                "due_date": 0.95,
                "currency": 0.99,
                "subtotal": 0.97,
                "tax": 0.96,
                "total": 0.99,
                "line_items": 0.95,
            },
        }
    )


def test_parse_plain_and_markdown_fenced_json() -> None:
    fenced = f"```json\n{_sample_payload()}\n```"
    data, conf = parse_extraction_json(fenced)
    assert data.vendor_name == "Acme Corp"
    assert conf.total == pytest.approx(0.99)


def test_openrouter_extractor_retries_once_on_malformed_json(tmp_path: Path) -> None:
    (tmp_path / "v1.txt").write_text("Extract invoice JSON.", encoding="utf-8")
    responses = iter(["not valid json", _sample_payload()])

    class FakeCompletions:
        def create(self, **kwargs):
            text = next(responses)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
                usage=SimpleNamespace(prompt_tokens=200, completion_tokens=50, cost=0.0005),
            )

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
    ext = OpenRouterExtractor(api_key="test-key", prompts_dir=tmp_path, client=fake_client)
    result = ext.extract(
        [b"fake-png"], model="google/gemini-2.5-flash", prompt_version="v1"
    )
    assert result.data.invoice_number == "INV-1"
    assert result.prompt_tokens == 400
    assert result.completion_tokens == 100
    assert result.cost_usd == pytest.approx(0.001)


def test_openrouter_extractor_raises_after_failed_retry(tmp_path: Path) -> None:
    (tmp_path / "v1.txt").write_text("Extract invoice JSON.", encoding="utf-8")

    class AlwaysBad:
        def create(self, **kwargs):
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="still broken"))],
                usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5),
            )

    ext = OpenRouterExtractor(
        api_key="k",
        prompts_dir=tmp_path,
        client=SimpleNamespace(chat=SimpleNamespace(completions=AlwaysBad())),
    )
    with pytest.raises(ExtractionError):
        ext.extract([b"fake-png"], model="google/gemini-2.5-flash")


def test_openrouter_extractor_rejects_unsupported_model(tmp_path: Path) -> None:
    (tmp_path / "v1.txt").write_text("Extract.", encoding="utf-8")
    ext = OpenRouterExtractor(api_key="k", prompts_dir=tmp_path, client=SimpleNamespace())
    with pytest.raises(ExtractionError):
        ext.extract([b"png"], model="unknown/model")


def test_openrouter_extractor_rejects_prompt_path_traversal(tmp_path: Path) -> None:
    (tmp_path / "outside.txt").write_text("leak", encoding="utf-8")
    sub = tmp_path / "prompts"
    sub.mkdir()
    ext = OpenRouterExtractor(api_key="k", prompts_dir=sub, client=SimpleNamespace())
    with pytest.raises(ExtractionError, match="Invalid prompt_version"):
        ext.extract([b"png"], model="google/gemini-2.5-flash", prompt_version="../outside")


def test_compute_cost_prefers_reported_and_falls_back_to_table() -> None:
    assert compute_cost_usd(
        "google/gemini-2.5-flash", 1000, 100, reported_cost=0.0123
    ) == pytest.approx(0.0123)
    fallback = compute_cost_usd(
        "google/gemini-2.5-flash", 1_000_000, 1_000_000, reported_cost=None
    )
    assert fallback == pytest.approx(0.30 + 2.50)


def test_mock_extractor_offline_zero_cost() -> None:
    ext = MockExtractor()
    res = ext.extract(
        [b"png"], model="google/gemini-2.5-flash", filename="sample_invoice.pdf"
    )
    assert res.cost_usd == 0.0
    assert res.data.vendor_name is not None


def test_parse_uppercase_fence_and_embedded_backticks() -> None:
    payload = _sample_payload().replace('"Service"', '"Code ```block``` item"')
    fenced = f"```JSON\n{payload}\n```"
    data, _ = parse_extraction_json(fenced)
    assert data.line_items[0].description == "Code ```block``` item"


def test_openrouter_falls_back_from_json_schema_to_json_object(tmp_path: Path) -> None:
    (tmp_path / "v1.txt").write_text("Extract invoice JSON.", encoding="utf-8")
    seen_formats: list[dict] = []

    class FallbackCompletions:
        def create(self, **kwargs):
            seen_formats.append(kwargs["response_format"])
            if kwargs["response_format"].get("type") == "json_schema":
                req = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
                raise BadRequestError(
                    "json_schema is not supported",
                    response=httpx.Response(400, request=req),
                    body=None,
                )
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=_sample_payload()))],
                usage=SimpleNamespace(prompt_tokens=100, completion_tokens=20, cost=0.0002),
            )

    ext = OpenRouterExtractor(
        api_key="k",
        prompts_dir=tmp_path,
        client=SimpleNamespace(chat=SimpleNamespace(completions=FallbackCompletions())),
    )
    result = ext.extract([b"png"], model="google/gemini-2.5-flash")
    assert result.data.vendor_name == "Acme Corp"
    assert [f["type"] for f in seen_formats] == ["json_schema", "json_object"]


def test_openrouter_prompt_does_not_leak_filename(tmp_path: Path) -> None:
    (tmp_path / "v1.txt").write_text("Extract invoice JSON.", encoding="utf-8")
    captured_texts: list[str] = []

    class CaptureCompletions:
        def create(self, **kwargs):
            for part in kwargs["messages"][0]["content"]:
                if part.get("type") == "text":
                    captured_texts.append(part["text"])
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=_sample_payload()))],
                usage=SimpleNamespace(prompt_tokens=10, completion_tokens=10, cost=0.0001),
            )

    ext = OpenRouterExtractor(
        api_key="k",
        prompts_dir=tmp_path,
        client=SimpleNamespace(chat=SimpleNamespace(completions=CaptureCompletions())),
    )
    ext.extract([b"png"], model="google/gemini-2.5-flash", filename="inv_15_math_mismatch.pdf")
    assert all("inv_15_math_mismatch" not in t for t in captured_texts)
