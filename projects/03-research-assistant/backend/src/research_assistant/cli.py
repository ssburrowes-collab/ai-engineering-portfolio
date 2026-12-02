"""CLI entry point for Research Assistant evaluations."""

from __future__ import annotations

import argparse
import sys
from typing import Sequence

from eval_harness import EvalStore, compare_runs

from research_assistant.config import load_settings
from research_assistant.eval_suite import SUITE_NAME, run_research_eval


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="research-assistant")
    sub = parser.add_subparsers(dest="command", required=True)

    eval_p = sub.add_parser("eval", help="Run the research-golden-v1 eval suite")
    eval_p.add_argument("--mode", choices=["mock", "live"], default="mock")
    eval_p.add_argument("--depth", choices=["shallow", "deep"], default="deep")
    eval_p.add_argument("--model", default=None)
    eval_p.add_argument("--max-cost-usd", type=float, default=None)

    cmp_p = sub.add_parser("compare", help="Compare two eval runs")
    cmp_p.add_argument("--baseline", default=None)
    cmp_p.add_argument("--candidate", default=None)
    cmp_p.add_argument("--latest", type=int, default=2)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = load_settings()

    if args.command == "eval":
        if args.mode == "live" and not settings.openrouter_api_key:
            print(
                "Error: OPENROUTER_API_KEY is not set. Set it in .env or run with --mode mock.",
                file=sys.stderr,
            )
            return 1
        model = args.model or settings.default_model
        report = run_research_eval(
            settings,
            model=model,
            mode=args.mode,
            depth=args.depth,
            max_cost_usd=args.max_cost_usd,
        )
        s = report.summary
        pass_rate = (s.passed_count / s.case_count) if s.case_count else 0.0
        print(
            f"Run {s.run_id} | model={s.model} | cases={s.case_count} | "
            f"passed={s.passed_count}/{s.case_count} ({pass_rate:.1%}) | "
            f"mean_score={s.mean_score:.3f} | p50={s.p50_latency_ms:.0f}ms | "
            f"cost=${s.total_cost_usd:.4f} | aborted_by_budget={s.aborted_by_budget}"
        )
        for k, v in sorted(s.extra_metrics.items()):
            print(f"  {k}: {v:.3f}")
        return 0

    if args.command == "compare":
        store = EvalStore(settings.db_path)
        if args.baseline and args.candidate:
            base = store.get_run(args.baseline)
            cand = store.get_run(args.candidate)
        else:
            runs = store.list_runs(suite_name=SUITE_NAME)[: max(2, args.latest)]
            if len(runs) < 2:
                print("Need at least 2 eval runs to compare.", file=sys.stderr)
                return 1
            cand = store.get_run(runs[0].run_id)
            base = store.get_run(runs[1].run_id)
        if base is None or cand is None:
            print("Run not found.", file=sys.stderr)
            return 1
        diff = compare_runs(base, cand)
        print(
            f"Baseline {diff.baseline.run_id} -> Candidate {diff.candidate.run_id} | "
            f"score_delta={diff.score_delta:+.3f} | "
            f"p50_delta={diff.latency_p50_delta_ms:+d}ms | "
            f"cost_delta=${diff.cost_delta_usd:+.4f}"
        )
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
