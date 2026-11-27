from pathlib import Path
import pytest

from eval_harness.compare import compare_runs
from eval_harness.store import EvalStore
from eval_harness.types import EvalCaseResult, EvalRunReport, EvalRunSummary


def _make_report(
    run_id: str, created_at: str, scores: list[tuple[str, float]], aborted: bool = False
) -> EvalRunReport:
    results = [
        EvalCaseResult(
            case_id=cid,
            passed=sc >= 0.85,
            score=sc,
            field_scores={"total": sc},
            predicted={"total": 100.0},
            expected={"total": 100.0},
            latency_ms=100,
            prompt_tokens=10,
            completion_tokens=5,
            cost_usd=0.001,
            tags=[],
        )
        for cid, sc in scores
    ]
    mean = sum(s for _, s in scores) / len(scores) if scores else 0.0
    summary = EvalRunSummary(
        run_id=run_id,
        suite_name="invoice-golden-v1",
        model="google/gemini-2.5-flash",
        prompt_version="v1",
        mode="mock",
        case_count=len(results),
        passed_count=sum(1 for r in results if r.passed),
        mean_score=mean,
        p50_latency_ms=100,
        p95_latency_ms=120,
        total_prompt_tokens=10 * len(results),
        total_completion_tokens=5 * len(results),
        total_cost_usd=0.001 * len(results),
        aborted_by_budget=aborted,
        created_at=created_at,
        extra_metrics={"routing_accuracy": 1.0},
    )
    return EvalRunReport(summary=summary, results=results)


def test_store_roundtrip_and_ordering(tmp_path: Path) -> None:
    store = EvalStore(tmp_path / "evals.db")
    store.init_schema()
    r1 = _make_report("run-1", "2026-11-26T10:00:00Z", [("c1", 0.8), ("c2", 1.0)])
    r2 = _make_report("run-2", "2026-11-26T11:00:00Z", [("c1", 1.0), ("c2", 1.0)])
    store.save_run(r1)
    store.save_run(r2)

    runs = store.list_runs()
    assert [r.run_id for r in runs] == ["run-2", "run-1"]
    loaded = store.get_run("run-1")
    assert loaded is not None
    assert loaded.summary.mean_score == pytest.approx(0.9)
    assert len(loaded.results) == 2
    assert store.get_run("missing") is None


def test_compare_runs_computes_deltas_and_markdown() -> None:
    base = _make_report("base", "2026-11-26T10:00:00Z", [("c1", 0.7), ("c2", 1.0)])
    cand = _make_report("cand", "2026-11-26T11:00:00Z", [("c1", 0.95), ("c2", 1.0)])
    diff = compare_runs(base, cand)
    assert diff.score_delta == pytest.approx(0.125)
    assert len(diff.case_diffs) == 2
    assert "c1" in diff.markdown_report
    assert "base" in diff.markdown_report and "cand" in diff.markdown_report


def test_compare_runs_handles_partial_budget_aborted_candidate() -> None:
    base = _make_report("base", "2026-11-26T10:00:00Z", [("c1", 0.8), ("c2", 0.9)])
    cand = _make_report("cand", "2026-11-26T11:00:00Z", [("c1", 1.0)], aborted=True)
    diff = compare_runs(base, cand)
    by_id = {d["case_id"]: d for d in diff.case_diffs}
    assert by_id["c1"]["delta"] == pytest.approx(0.2)
    assert by_id["c2"]["candidate_score"] is None
    assert by_id["c2"]["delta"] is None


def test_store_orders_same_timestamp_runs_by_rowid_desc(tmp_path: Path) -> None:
    store = EvalStore(tmp_path / "evals.db")
    store.init_schema()
    same_ts = "2026-11-26T10:00:00Z"
    store.save_run(_make_report("run-first", same_ts, [("c1", 0.8)]))
    store.save_run(_make_report("run-second", same_ts, [("c1", 0.9)]))
    runs = store.list_runs()
    assert [r.run_id for r in runs] == ["run-second", "run-first"]
