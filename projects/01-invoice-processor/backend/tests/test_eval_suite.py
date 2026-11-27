import importlib.util
import json
from pathlib import Path
import pytest

from invoice_processor.config import Settings
from invoice_processor.eval_suite import (
    load_golden_cases,
    run_invoice_eval,
    score_invoice_prediction,
)


def _load_generator():
    path = Path(__file__).resolve().parents[2] / "dataset" / "generate_dataset.py"
    spec = importlib.util.spec_from_file_location("generate_dataset", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_generate_dataset_creates_17_valid_invoices_and_labels(tmp_path: Path) -> None:
    gen = _load_generator()
    manifest_path = gen.generate_golden_dataset(tmp_path, seed=42)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert len(manifest["cases"]) == 17
    statuses = [c["expected_status"] for c in manifest["cases"]]
    assert statuses.count("auto_approved") == 15
    assert statuses.count("needs_review") == 2
    for c in manifest["cases"]:
        assert (tmp_path / c["file_path"]).exists()
        assert (tmp_path / c["label_path"]).exists()


def test_score_normalization_and_line_item_f1() -> None:
    expected = {
        "data": {
            "vendor_name": "Northwind   Logistics",
            "invoice_number": "#INV-100",
            "invoice_date": "2026-11-01",
            "due_date": None,
            "currency": "usd",
            "line_items": [
                {
                    "description": "Cloud Hosting Plan",
                    "quantity": 1,
                    "unit_price": 100.0,
                    "amount": 100.0,
                }
            ],
            "subtotal": 100.0,
            "tax": 0.0,
            "total": 100.0,
        },
        "expected_status": "auto_approved",
    }
    predicted = {
        "data": {
            "vendor_name": "northwind logistics",
            "invoice_number": "inv-100",
            "invoice_date": "2026-11-01",
            "due_date": None,
            "currency": "USD",
            "line_items": [
                {
                    "description": "Cloud Hosting Plan",
                    "quantity": 1,
                    "unit_price": 100.0,
                    "amount": 100.01,
                }
            ],
            "subtotal": 100.01,
            "tax": 0.0,
            "total": 100.01,
        },
        "predicted_status": "auto_approved",
    }
    res = score_invoice_prediction(expected, predicted)
    assert res.score == pytest.approx(1.0)
    assert res.passed is True


def test_pass_rule_requires_score_085_and_matching_routing() -> None:
    expected = {
        "data": {
            "vendor_name": "A",
            "invoice_number": "1",
            "invoice_date": "2026-01-01",
            "due_date": None,
            "currency": "USD",
            "line_items": [],
            "subtotal": 10.0,
            "tax": 0.0,
            "total": 10.0,
        },
        "expected_status": "needs_review",
    }
    predicted = {"data": expected["data"], "predicted_status": "auto_approved"}
    res = score_invoice_prediction(expected, predicted)
    assert res.score == pytest.approx(1.0)
    assert res.passed is False


def test_run_invoice_eval_mock_end_to_end_persists_to_sqlite(tmp_path: Path) -> None:
    gen = _load_generator()
    ds_dir = tmp_path / "dataset"
    gen.generate_golden_dataset(ds_dir, seed=42)
    cases = load_golden_cases(ds_dir)
    assert len(cases) == 17

    settings = Settings(
        openrouter_api_key="",
        default_model="google/gemini-2.5-flash",
        db_path=tmp_path / "app.db",
        uploads_dir=tmp_path / "uploads",
        dataset_dir=ds_dir,
        prompts_dir=Path(__file__).resolve().parents[1] / "prompts",
        frontend_dist_dir=tmp_path / "dist",
        eval_max_cost_usd=0.25,
    )
    report = run_invoice_eval(settings, model="google/gemini-2.5-flash", mode="mock")
    assert report.summary.case_count == 17
    assert report.summary.total_cost_usd == 0.0
    assert report.summary.extra_metrics["routing_accuracy"] == pytest.approx(1.0)


def test_score_tax_rate_field() -> None:
    expected = {
        "data": {
            "vendor_name": "Zylker",
            "invoice_number": "INV-2",
            "invoice_date": "2023-05-18",
            "due_date": "2023-05-18",
            "currency": "USD",
            "line_items": [],
            "subtotal": 61.97,
            "tax": None,
            "tax_rate": 5.0,
            "total": 65.06,
        },
        "expected_status": "auto_approved",
    }
    predicted_match = {
        "data": dict(expected["data"], tax_rate=5.0),
        "predicted_status": "auto_approved",
    }
    res_ok = score_invoice_prediction(expected, predicted_match)
    assert res_ok.field_scores["tax_rate"] == pytest.approx(1.0)
    assert res_ok.score == pytest.approx(1.0)

    predicted_miss = {
        "data": dict(expected["data"], tax_rate=8.0),
        "predicted_status": "auto_approved",
    }
    res_bad = score_invoice_prediction(expected, predicted_miss)
    assert res_bad.field_scores["tax_rate"] == pytest.approx(0.0)


def test_cli_live_mode_fails_fast_without_api_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from eval_harness import EvalStore
    from invoice_processor import cli

    settings = Settings(
        openrouter_api_key="",
        default_model="google/gemini-2.5-flash",
        db_path=tmp_path / "cli.db",
        uploads_dir=tmp_path / "uploads",
        dataset_dir=tmp_path / "dataset",
        prompts_dir=Path(__file__).resolve().parents[1] / "prompts",
        frontend_dist_dir=tmp_path / "dist",
        eval_max_cost_usd=0.25,
    )
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    rc = cli.main(["eval", "--mode", "live"])
    assert rc == 1
    assert EvalStore(settings.db_path).list_runs() == []
