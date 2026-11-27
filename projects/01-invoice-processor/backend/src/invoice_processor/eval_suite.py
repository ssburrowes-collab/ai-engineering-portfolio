"""Invoice golden-dataset loader, scorer, and eval_harness runner."""

from difflib import SequenceMatcher
import json
from pathlib import Path
import re
from typing import Any, Literal

from eval_harness import (
    EvalCase,
    EvalCaseResult,
    EvalRunReport,
    EvalStore,
    PredictionOutput,
    ScorerResult,
    run_eval_suite,
)

from invoice_processor.config import Settings
from invoice_processor.extractor import (
    ExtractorProtocol,
    MockExtractor,
    OpenRouterExtractor,
)
from invoice_processor.ingest import ingest_invoice_bytes

SUITE_NAME = "invoice-golden-v1"
NUMERIC_TOLERANCE = 0.01
LINE_ITEM_SIMILARITY_THRESHOLD = 0.70
PASS_SCORE_THRESHOLD = 0.85

_TOP_LEVEL_FIELDS = (
    "vendor_name",
    "invoice_number",
    "invoice_date",
    "due_date",
    "currency",
    "subtotal",
    "tax",
    "tax_rate",
    "total",
)


def _norm_text(val: Any, strip_hash: bool = False) -> str | None:
    if val is None:
        return None
    text = re.sub(r"\s+", " ", str(val).strip()).lower()
    if strip_hash:
        text = text.lstrip("#").strip()
    return text or None


def _score_top_level_field(field: str, exp: Any, pred: Any) -> float:
    if field == "vendor_name":
        return 1.0 if _norm_text(exp) == _norm_text(pred) else 0.0
    if field == "invoice_number":
        return 1.0 if _norm_text(exp, strip_hash=True) == _norm_text(pred, strip_hash=True) else 0.0
    if field in ("invoice_date", "due_date"):
        return 1.0 if _norm_text(exp) == _norm_text(pred) else 0.0
    if field == "currency":
        return 1.0 if _norm_text(exp) == _norm_text(pred) else 0.0
    if field in ("subtotal", "tax", "tax_rate", "total"):
        if exp is None and pred is None:
            return 1.0
        if exp is None or pred is None:
            return 0.0
        try:
            return 1.0 if round(abs(float(exp) - float(pred)), 6) <= NUMERIC_TOLERANCE else 0.0
        except (TypeError, ValueError):
            return 0.0
    return 0.0


def _score_line_items(expected_items: list[dict[str, Any]], predicted_items: list[dict[str, Any]]) -> float:
    if not expected_items and not predicted_items:
        return 1.0
    if not expected_items or not predicted_items:
        return 0.0

    used_pred: set[int] = set()
    matched = 0
    for exp_item in expected_items:
        exp_desc = _norm_text(exp_item.get("description", "")) or ""
        exp_amt = float(exp_item.get("amount", 0.0))
        best_idx: int | None = None
        best_ratio = 0.0
        for idx, pred_item in enumerate(predicted_items):
            if idx in used_pred:
                continue
            pred_desc = _norm_text(pred_item.get("description", "")) or ""
            try:
                pred_amt = float(pred_item.get("amount", 0.0))
            except (TypeError, ValueError):
                continue
            if round(abs(exp_amt - pred_amt), 6) > NUMERIC_TOLERANCE:
                continue
            ratio = SequenceMatcher(None, exp_desc, pred_desc).ratio()
            if ratio >= LINE_ITEM_SIMILARITY_THRESHOLD and ratio > best_ratio:
                best_ratio = ratio
                best_idx = idx
        if best_idx is not None:
            used_pred.add(best_idx)
            matched += 1

    precision = matched / len(predicted_items)
    recall = matched / len(expected_items)
    if precision + recall == 0.0:
        return 0.0
    return (2.0 * precision * recall) / (precision + recall)


def load_golden_cases(dataset_dir: Path) -> list[EvalCase]:
    """Load the 16 golden invoice cases and labels from manifest.json."""
    manifest_path = dataset_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Golden dataset manifest not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    cases: list[EvalCase] = []
    for entry in manifest["cases"]:
        label = json.loads((dataset_dir / entry["label_path"]).read_text(encoding="utf-8"))
        cases.append(
            EvalCase(
                case_id=entry["case_id"],
                input_ref=str((dataset_dir / entry["file_path"]).resolve()),
                expected={
                    "data": label["data"],
                    "expected_status": label["expected_status"],
                },
                tags=entry.get("tags", []),
            )
        )
    return cases


def score_invoice_prediction(
    expected: dict[str, Any], predicted: dict[str, Any]
) -> ScorerResult:
    """Compute field scores, line-item F1, overall score, and pass boolean."""
    exp_data = expected.get("data", {})
    pred_data = predicted.get("data", {})

    field_scores: dict[str, float] = {}
    for field in _TOP_LEVEL_FIELDS:
        field_scores[field] = _score_top_level_field(
            field, exp_data.get(field), pred_data.get(field)
        )

    top_level_avg = sum(field_scores.values()) / float(len(_TOP_LEVEL_FIELDS))
    line_item_f1 = _score_line_items(
        exp_data.get("line_items", []), pred_data.get("line_items", [])
    )
    field_scores["line_items_f1"] = line_item_f1

    overall_score = 0.70 * top_level_avg + 0.30 * line_item_f1
    routing_match = predicted.get("predicted_status") == expected.get("expected_status")
    field_scores["routing_match"] = 1.0 if routing_match else 0.0

    passed = (overall_score >= PASS_SCORE_THRESHOLD) and routing_match
    return ScorerResult(passed=passed, score=overall_score, field_scores=field_scores)


def _compute_routing_accuracy(results: list[EvalCaseResult]) -> dict[str, float]:
    if not results:
        return {"routing_accuracy": 0.0}
    matches = sum(1 for r in results if r.field_scores.get("routing_match", 0.0) >= 1.0)
    return {"routing_accuracy": matches / float(len(results))}


def run_invoice_eval(
    settings: Settings,
    *,
    model: str,
    prompt_version: str = "v1",
    mode: Literal["mock", "live"] = "mock",
    max_cost_usd: float | None = None,
    extractor_override: ExtractorProtocol | None = None,
) -> EvalRunReport:
    """Execute the invoice golden suite and save the report into SQLite."""
    cases = load_golden_cases(settings.dataset_dir)
    if extractor_override is not None:
        extractor: ExtractorProtocol = extractor_override
    elif mode == "live":
        extractor = OpenRouterExtractor(
            api_key=settings.openrouter_api_key,
            prompts_dir=settings.prompts_dir,
        )
    else:
        extractor = MockExtractor(dataset_dir=settings.dataset_dir)

    budget_cap = max_cost_usd if max_cost_usd is not None else (
        settings.eval_max_cost_usd if mode == "live" else None
    )

    def predictor(case: EvalCase) -> PredictionOutput:
        file_path = Path(case.input_ref)
        ingested = ingest_invoice_bytes(file_path.name, file_path.read_bytes())
        result = extractor.extract(
            ingested.page_png_bytes,
            model=model,
            prompt_version=prompt_version,
            filename=file_path.name,
        )
        return PredictionOutput(
            predicted={
                "data": result.data.model_dump(),
                "predicted_status": result.status,
                "issues": [i.model_dump() for i in result.issues],
            },
            latency_ms=result.latency_ms,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            cost_usd=result.cost_usd,
        )

    report = run_eval_suite(
        SUITE_NAME,
        cases,
        predictor,
        lambda c, p: score_invoice_prediction(c.expected, p.predicted),
        model=model,
        prompt_version=prompt_version,
        mode=mode,
        max_cost_usd=budget_cap,
        extra_metrics_fn=_compute_routing_accuracy,
    )

    store = EvalStore(settings.db_path)
    store.init_schema()
    store.save_run(report)
    return report
