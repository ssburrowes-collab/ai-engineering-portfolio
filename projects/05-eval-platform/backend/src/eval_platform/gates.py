"""CI/CD regression gate engine comparing baseline vs candidate EvalRunReport."""

from __future__ import annotations

from eval_harness import EvalRunReport, compare_runs

from eval_platform.models import GateCheckResult, GatePolicy, GateVerdict


def evaluate_regression_gate(
    baseline: EvalRunReport,
    candidate: EvalRunReport,
    policy: GatePolicy,
) -> GateVerdict:
    diff = compare_runs(baseline, candidate)
    cand_s = candidate.summary
    base_s = baseline.summary

    cand_pass_rate = (cand_s.passed_count / cand_s.case_count) if cand_s.case_count else 0.0
    score_drop = round(base_s.mean_score - cand_s.mean_score, 4)
    p50_increase = diff.latency_p50_delta_ms

    base_map = {r.case_id: r for r in baseline.results}
    cand_map = {r.case_id: r for r in candidate.results}
    missing_cases = [cid for cid in base_map if cid not in cand_map]

    suite_matches = base_s.suite_name == cand_s.suite_name
    run_complete = (
        not cand_s.aborted_by_budget
        and cand_s.case_count > 0
        and len(missing_cases) == 0
    )

    checks = [
        GateCheckResult(
            name="suite_match",
            passed=suite_matches,
            actual=f"{base_s.suite_name} vs {cand_s.suite_name}",
            threshold="matching suite_name",
        ),
        GateCheckResult(
            name="run_complete",
            passed=run_complete,
            actual=(
                f"cases={cand_s.case_count}/{base_s.case_count}, "
                f"aborted={cand_s.aborted_by_budget}, missing={len(missing_cases)}"
            ),
            threshold="not aborted, case_count > 0, 0 missing baseline cases",
        ),
        GateCheckResult(
            name="min_pass_rate",
            passed=cand_pass_rate >= policy.min_pass_rate,
            actual=f"{cand_pass_rate:.1%}",
            threshold=f">= {policy.min_pass_rate:.1%}",
        ),
        GateCheckResult(
            name="max_score_drop",
            passed=score_drop <= policy.max_score_drop,
            actual=f"{score_drop:+.4f}",
            threshold=f"<= {policy.max_score_drop:.4f}",
        ),
        GateCheckResult(
            name="max_p50_latency_increase_ms",
            passed=p50_increase <= policy.max_p50_latency_increase_ms,
            actual=f"{p50_increase:+d} ms",
            threshold=f"<= +{policy.max_p50_latency_increase_ms} ms",
        ),
        GateCheckResult(
            name="max_cost_usd",
            passed=cand_s.total_cost_usd <= policy.max_cost_usd,
            actual=f"${cand_s.total_cost_usd:.4f}",
            threshold=f"<= ${policy.max_cost_usd:.4f}",
        ),
    ]

    regressed: list[str] = list(missing_cases)
    improved: list[str] = []
    for cr in candidate.results:
        br = base_map.get(cr.case_id)
        if br is None:
            continue
        if (br.passed and not cr.passed) or (br.score - cr.score > 0.05):
            regressed.append(cr.case_id)
        elif (not br.passed and cr.passed) or (cr.score - br.score > 0.05):
            improved.append(cr.case_id)

    overall_passed = all(c.passed for c in checks)
    status_str = "PASS" if overall_passed else "FAIL"
    lines = [
        f"## Regression Gate: {status_str}",
        f"- Baseline: `{base_s.run_id}` (score `{base_s.mean_score:.3f}`, p50 `{base_s.p50_latency_ms}ms`)",
        f"- Candidate: `{cand_s.run_id}` (score `{cand_s.mean_score:.3f}`, p50 `{cand_s.p50_latency_ms}ms`)",
        "",
        "| Check | Status | Actual | Threshold |",
        "| --- | --- | --- | --- |",
    ]
    for chk in checks:
        lines.append(
            f"| `{chk.name}` | {'PASS' if chk.passed else 'FAIL'} | {chk.actual} | {chk.threshold} |"
        )
    if regressed:
        lines.append(f"\nRegressed cases: {', '.join(regressed)}")
    if improved:
        lines.append(f"\nImproved cases: {', '.join(improved)}")

    return GateVerdict(
        passed=overall_passed,
        baseline_run_id=base_s.run_id,
        candidate_run_id=cand_s.run_id,
        checks=checks,
        regressed_cases=regressed,
        improved_cases=improved,
        markdown_report="\n".join(lines),
    )
