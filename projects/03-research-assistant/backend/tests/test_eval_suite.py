import importlib.util
import json
from pathlib import Path
import pytest

from eval_harness import EvalStore

from research_assistant import cli
from research_assistant.config import Settings
from research_assistant.eval_suite import (
    load_golden_topics,
    run_research_eval,
    score_research_report,
)


def _load_generator():
    path = Path(__file__).resolve().parents[2] / "dataset" / "generate_corpus.py"
    spec = importlib.util.spec_from_file_location("generate_research_corpus", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_generate_research_corpus_creates_10_articles_and_12_topics(tmp_path: Path) -> None:
    gen = _load_generator()
    manifest_path = gen.generate_research_corpus(tmp_path, seed=42)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert len(manifest["articles"]) == 10
    for art in manifest["articles"]:
        assert (tmp_path / art["file_path"]).exists()

    cases = load_golden_topics(tmp_path)
    assert len(cases) == 12
    oos_count = sum(1 for c in cases if c.expected["expect_insufficient_evidence"])
    assert oos_count == 2


def test_score_research_report_answerable_and_out_of_scope() -> None:
    expected = {
        "expect_insufficient_evidence": False,
        "expected_source_ids": ["src_01", "src_02"],
        "expected_facts": ["40 percent", "$115"],
    }
    predicted = {
        "sources": [{"source_id": "src_01"}, {"source_id": "src_02"}],
        "report": {
            "executive_summary": "LFP cuts curtailment by 40 percent [1] at $115 per kWh [2].",
            "sections": [{"heading": "Costs", "body": "Pack costs hit $115 [2]."}],
            "findings": ["40 percent reduction [1]."],
            "evidence_gaps": [],
            "insufficient_evidence": False,
            "citations": [
                {"index": 1, "source_id": "src_01", "title": "A", "url": "https://a", "excerpt": "x"},
                {"index": 2, "source_id": "src_02", "title": "B", "url": "https://b", "excerpt": "y"},
            ],
            "unverified_citations": [],
        },
    }
    res = score_research_report(expected, predicted)
    assert res.score == pytest.approx(1.0)
    assert res.passed is True

    exp_oos = {
        "expect_insufficient_evidence": True,
        "expected_source_ids": [],
        "expected_facts": [],
    }
    pred_oos = {
        "sources": [],
        "report": {
            "executive_summary": "Insufficient evidence.",
            "sections": [],
            "findings": [],
            "evidence_gaps": ["No sources found."],
            "insufficient_evidence": True,
            "citations": [],
            "unverified_citations": [],
        },
    }
    res_oos = score_research_report(exp_oos, pred_oos)
    assert res_oos.score == pytest.approx(1.0)
    assert res_oos.passed is True


def test_run_research_eval_mock_persists_run(tmp_path: Path) -> None:
    gen = _load_generator()
    ds_dir = tmp_path / "dataset"
    gen.generate_research_corpus(ds_dir, seed=42)
    settings = Settings(
        openrouter_api_key="",
        default_model="openai/gpt-4o-mini",
        db_path=tmp_path / "research.db",
        dataset_dir=ds_dir,
        prompts_dir=Path(__file__).resolve().parents[1] / "prompts",
        frontend_dist_dir=tmp_path / "dist",
        eval_max_cost_usd=0.25,
    )
    report = run_research_eval(settings, model="openai/gpt-4o-mini", mode="mock", depth="deep")
    assert report.summary.case_count == 12
    assert report.summary.total_cost_usd == 0.0
    assert "mean_source_recall" in report.summary.extra_metrics
    assert len(EvalStore(settings.db_path).list_runs()) == 1


def test_cli_live_mode_fails_fast_without_api_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(
        openrouter_api_key="",
        default_model="openai/gpt-4o-mini",
        db_path=tmp_path / "cli.db",
        dataset_dir=tmp_path / "dataset",
        prompts_dir=Path(__file__).resolve().parents[1] / "prompts",
        frontend_dist_dir=tmp_path / "dist",
        eval_max_cost_usd=0.25,
    )
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    rc = cli.main(["eval", "--mode", "live"])
    assert rc == 1
    assert EvalStore(settings.db_path).list_runs() == []
