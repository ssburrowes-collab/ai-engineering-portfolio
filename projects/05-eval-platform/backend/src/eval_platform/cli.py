"""CLI entry point for Evaluation Platform (eval, compare, gate)."""

from __future__ import annotations

import argparse
import sys
from typing import Sequence

from eval_harness import compare_runs
from pydantic import ValidationError

from eval_platform.config import load_settings
from eval_platform.experiments import run_prompt_ab_eval
from eval_platform.gates import evaluate_regression_gate
from eval_platform.models import GatePolicy
from eval_platform.registry import EvalRegistry


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="eval-platform")
    sub = parser.add_subparsers(dest="command", required=True)

    eval_p = sub.add_parser("eval", help="Run prompt-ab-golden-v1 experiment")
    eval_p.add_argument("--mode", choices=["mock", "live"], default="mock")
    eval_p.add_argument("--prompt-version", choices=["v1_naive", "v2_structured"], default="v2_structured")
    eval_p.add_argument("--model", default=None)
    eval_p.add_argument("--llm-judge", action="store_true")
    eval_p.add_argument("--max-cost-usd", type=float, default=None)

    gate_p = sub.add_parser("gate", help="Run CI/CD regression gate on latest 2 runs of a project")
    gate_p.add_argument("--project", default="05-eval-platform")
    gate_p.add_argument("--baseline", default=None)
    gate_p.add_argument("--candidate", default=None)
    gate_p.add_argument("--min-pass-rate", type=float, default=0.80)
    gate_p.add_argument("--max-score-drop", type=float, default=0.05)
    gate_p.add_argument("--max-p50-latency-increase-ms", type=int, default=1000)
    gate_p.add_argument("--max-cost-usd", type=float, default=0.25)

    cmp_p = sub.add_parser("compare", help="Compare two runs for a project")
    cmp_p.add_argument("--project", default="05-eval-platform")
    cmp_p.add_argument("--baseline", default=None)
    cmp_p.add_argument("--candidate", default=None)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = load_settings()

    if args.command == "eval":
        if args.mode == "live" and not settings.openrouter_api_key:
            print("Error: OPENROUTER_API_KEY is not set.", file=sys.stderr)
            return 1
        model = args.model or settings.default_model
        try:
            report = run_prompt_ab_eval(
                settings,
                model=model,
                prompt_version=args.prompt_version,
                mode=args.mode,
                use_llm_judge=args.llm_judge,
                max_cost_usd=args.max_cost_usd,
            )
        except (ValueError, FileNotFoundError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        s = report.summary
        pr = (s.passed_count / s.case_count) if s.case_count else 0.0
        print(
            f"Run {s.run_id} | prompt={s.prompt_version} | model={s.model} | "
            f"passed={s.passed_count}/{s.case_count} ({pr:.1%}) | "
            f"mean_score={s.mean_score:.3f} | p50={s.p50_latency_ms:.0f}ms | "
            f"cost=${s.total_cost_usd:.4f} | aborted_by_budget={s.aborted_by_budget}"
        )
        for k, v in sorted(s.extra_metrics.items()):
            print(f"  {k}: {v:.3f}")
        return 0

    reg = EvalRegistry(settings)

    if args.command in ("compare", "gate"):
        if bool(args.baseline) != bool(args.candidate):
            print("Error: --baseline and --candidate must be provided together.", file=sys.stderr)
            return 1
        try:
            if args.baseline and args.candidate:
                base = reg.get_run(args.project, args.baseline)
                cand = reg.get_run(args.project, args.candidate)
            else:
                runs = reg.list_runs(project_id=args.project, limit=2)
                if len(runs) < 2:
                    print(f"Need at least 2 runs in {args.project}.", file=sys.stderr)
                    return 1
                cand = reg.get_run(args.project, str(runs[0]["run_id"]))
                base = reg.get_run(args.project, str(runs[1]["run_id"]))
        except KeyError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        if base is None or cand is None:
            print("Run not found.", file=sys.stderr)
            return 1

        if args.command == "compare":
            diff = compare_runs(base, cand)
            print(
                f"Baseline {diff.baseline.run_id} -> Candidate {diff.candidate.run_id} | "
                f"score_delta={diff.score_delta:+.3f} | "
                f"p50_delta={diff.latency_p50_delta_ms:+d}ms | "
                f"cost_delta=${diff.cost_delta_usd:+.4f}"
            )
            return 0

        try:
            policy = GatePolicy(
                min_pass_rate=args.min_pass_rate,
                max_score_drop=args.max_score_drop,
                max_p50_latency_increase_ms=args.max_p50_latency_increase_ms,
                max_cost_usd=args.max_cost_usd,
            )
        except ValidationError as exc:
            print(f"Invalid gate policy: {exc}", file=sys.stderr)
            return 1
        verdict = evaluate_regression_gate(base, cand, policy)
        print(verdict.markdown_report)
        return 0 if verdict.passed else 2

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
