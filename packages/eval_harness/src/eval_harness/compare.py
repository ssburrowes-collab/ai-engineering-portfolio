"""Baseline vs candidate evaluation run comparison helpers."""

from typing import Any

from eval_harness.types import EvalComparison, EvalRunReport


def compare_runs(baseline: EvalRunReport, candidate: EvalRunReport) -> EvalComparison:
    """Compare two evaluation runs across summary metrics and per-case scores."""
    base_by_id = {r.case_id: r for r in baseline.results}
    cand_by_id = {r.case_id: r for r in candidate.results}

    ordered_ids: list[str] = list(base_by_id.keys())
    for cid in cand_by_id:
        if cid not in base_by_id:
            ordered_ids.append(cid)

    case_diffs: list[dict[str, Any]] = []
    for cid in ordered_ids:
        b = base_by_id.get(cid)
        c = cand_by_id.get(cid)
        b_score = b.score if b is not None else None
        c_score = c.score if c is not None else None
        delta = (c_score - b_score) if (b_score is not None and c_score is not None) else None
        case_diffs.append(
            {
                "case_id": cid,
                "baseline_score": b_score,
                "candidate_score": c_score,
                "delta": delta,
                "baseline_passed": b.passed if b is not None else None,
                "candidate_passed": c.passed if c is not None else None,
            }
        )

    score_delta = candidate.summary.mean_score - baseline.summary.mean_score
    latency_p50_delta_ms = candidate.summary.p50_latency_ms - baseline.summary.p50_latency_ms
    cost_delta_usd = candidate.summary.total_cost_usd - baseline.summary.total_cost_usd

    lines = [
        f"## Eval comparison: `{baseline.summary.run_id}` vs `{candidate.summary.run_id}`",
        "",
        "| Metric | Baseline | Candidate | Delta |",
        "| --- | --- | --- | --- |",
        f"| Model | {baseline.summary.model} | {candidate.summary.model} | - |",
        f"| Mean score | {baseline.summary.mean_score:.4f} | {candidate.summary.mean_score:.4f} | {score_delta:+.4f} |",
        f"| Passed | {baseline.summary.passed_count}/{baseline.summary.case_count} | {candidate.summary.passed_count}/{candidate.summary.case_count} | {candidate.summary.passed_count - baseline.summary.passed_count:+d} |",
        f"| p50 latency (ms) | {baseline.summary.p50_latency_ms} | {candidate.summary.p50_latency_ms} | {latency_p50_delta_ms:+d} |",
        f"| Cost (USD) | ${baseline.summary.total_cost_usd:.5f} | ${candidate.summary.total_cost_usd:.5f} | ${cost_delta_usd:+.5f} |",
        "",
        "### Case diffs",
        "",
        "| Case ID | Baseline | Candidate | Delta |",
        "| --- | --- | --- | --- |",
    ]
    for d in case_diffs:
        b_txt = f"{d['baseline_score']:.3f}" if d["baseline_score"] is not None else "n/a"
        c_txt = f"{d['candidate_score']:.3f}" if d["candidate_score"] is not None else "n/a"
        delta_txt = f"{d['delta']:+.3f}" if d["delta"] is not None else "n/a"
        lines.append(f"| {d['case_id']} | {b_txt} | {c_txt} | {delta_txt} |")

    return EvalComparison(
        baseline=baseline.summary,
        candidate=candidate.summary,
        score_delta=score_delta,
        latency_p50_delta_ms=latency_p50_delta_ms,
        cost_delta_usd=cost_delta_usd,
        case_diffs=case_diffs,
        markdown_report="\n".join(lines),
    )
