import importlib.util
import json
from pathlib import Path
import pytest

from eval_harness import EvalStore

from document_assistant import cli
from document_assistant.config import Settings
from document_assistant.eval_suite import (
    load_golden_qa_cases,
    run_rag_eval,
    score_rag_prediction,
)


def _load_generator():
    path = Path(__file__).resolve().parents[2] / "dataset" / "generate_corpus.py"
    spec = importlib.util.spec_from_file_location("generate_corpus", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_generate_company_corpus_creates_6_docs_and_20_qa(tmp_path: Path) -> None:
    gen = _load_generator()
    manifest_path = gen.generate_company_corpus(tmp_path, seed=42)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert len(manifest["documents"]) == 6
    for doc in manifest["documents"]:
        assert (tmp_path / doc["file_path"]).exists()

    cases = load_golden_qa_cases(tmp_path)
    assert len(cases) == 20
    abstain_count = sum(1 for c in cases if c.expected["should_abstain"])
    assert abstain_count == 4


def test_score_rag_prediction_answerable_and_unanswerable() -> None:
    expected = {
        "should_abstain": False,
        "expected_doc_filenames": ["01_employee_handbook.md"],
        "expected_evidence_terms": ["20 days", "5 unused days"],
    }
    predicted = {
        "answer": "Employees get 20 days of PTO and can carry over 5 unused days [1].",
        "abstained": False,
        "citations": [{"index": 1, "chunk_id": "d1_0", "filename": "01_employee_handbook.md"}],
        "hallucinated_citations": [],
        "retrieved_chunks": [
            {
                "rank": 1,
                "chunk": {
                    "filename": "01_employee_handbook.md",
                    "text": "Full-time employees accrue 20 days of PTO and may carry over 5 unused days.",
                },
            }
        ],
    }
    res = score_rag_prediction(expected, predicted)
    assert res.score == pytest.approx(1.0)
    assert res.passed is True

    exp_abstain = {
        "should_abstain": True,
        "expected_doc_filenames": [],
        "expected_evidence_terms": [],
    }
    pred_abstain = {
        "answer": "Not found in the indexed documents.",
        "abstained": True,
        "citations": [],
        "hallucinated_citations": [],
        "retrieved_chunks": [],
    }
    res_abs = score_rag_prediction(exp_abstain, pred_abstain)
    assert res_abs.score == pytest.approx(1.0)
    assert res_abs.passed is True

    # Unrelated chunk from right doc must not count as recall_at_k or mrr hit,
    # and wrongly abstaining on an answerable question must score 0.0 for citation_valid.
    pred_wrong_chunk = {
        "answer": "Not found in the indexed documents.",
        "abstained": True,
        "citations": [],
        "hallucinated_citations": [],
        "retrieved_chunks": [
            {
                "rank": 1,
                "chunk": {
                    "filename": "01_employee_handbook.md",
                    "text": "Office coffee machines are restocked every Monday.",
                },
            }
        ],
    }
    res_wrong = score_rag_prediction(expected, pred_wrong_chunk)
    assert res_wrong.field_scores["recall_at_k"] == 0.0
    assert res_wrong.field_scores["mrr"] == 0.0
    assert res_wrong.field_scores["citation_valid"] == 0.0
    assert res_wrong.passed is False


def test_run_rag_eval_mock_uses_isolated_db_and_persists_run(tmp_path: Path) -> None:
    gen = _load_generator()
    ds_dir = tmp_path / "dataset"
    gen.generate_company_corpus(ds_dir, seed=42)

    settings = Settings(
        openrouter_api_key="",
        default_model="google/gemini-2.5-flash",
        embedding_model="openai/text-embedding-3-small",
        db_path=tmp_path / "rag.db",
        uploads_dir=tmp_path / "uploads",
        dataset_dir=ds_dir,
        prompts_dir=Path(__file__).resolve().parents[1] / "prompts",
        frontend_dist_dir=tmp_path / "dist",
        eval_max_cost_usd=0.25,
    )
    report = run_rag_eval(settings, model="google/gemini-2.5-flash", mode="mock", retrieval_mode="hybrid")
    assert report.summary.case_count == 20
    assert report.summary.total_cost_usd == 0.0
    assert "mean_recall_at_k" in report.summary.extra_metrics
    assert len(EvalStore(settings.db_path).list_runs()) == 1


def test_cli_live_mode_fails_fast_without_api_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(
        openrouter_api_key="",
        default_model="google/gemini-2.5-flash",
        embedding_model="openai/text-embedding-3-small",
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
