"""Command-line runner for invoice evaluation benchmarks and run comparisons."""

import argparse
import sys

from eval_harness import EvalStore, compare_runs

from invoice_processor.config import load_settings
from invoice_processor.eval_suite import run_invoice_eval


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Invoice processor CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    eval_p = sub.add_parser("eval", help="Run the 16-case golden invoice evaluation suite")
    eval_p.add_argument("--mode", choices=["mock", "live"], default="mock")
    eval_p.add_argument("--model", default=None)
    eval_p.add_argument("--prompt-version", default="v1")
    eval_p.add_argument("--max-cost-usd", type=float, default=None)

    cmp_p = sub.add_parser("compare", help="Compare two stored evaluation runs")
    cmp_p.add_argument("--latest", type=int, default=None)
    cmp_p.add_argument("--baseline", default=None)
    cmp_p.add_argument("--candidate", default=None)

    args = parser.parse_args(argv)
    settings = load_settings()

    if args.command == "eval":
        if args.mode == "live" and not settings.openrouter_api_key:
            print(
                "OPENROUTER_API_KEY is not configured. Set it in .env before running live evals.",
                file=sys.stderr,
            )
            return 1
        model = args.model or settings.default_model
        report = run_invoice_eval(
            settings,
            model=model,
            prompt_version=args.prompt_version,
            mode=args.mode,
            max_cost_usd=args.max_cost_usd,
        )
        s = report.summary
        print(
            f"Run {s.run_id} | model={s.model} | mode={s.mode} | "
            f"passed={s.passed_count}/{s.case_count} | mean_score={s.mean_score:.4f} | "
            f"routing_acc={s.extra_metrics.get('routing_accuracy', 0.0):.4f} | "
            f"p50={s.p50_latency_ms}ms | p95={s.p95_latency_ms}ms | "
            f"cost=${s.total_cost_usd:.5f} | aborted={s.aborted_by_budget}"
        )
        for res in report.results:
            if not res.passed or res.error:
                print(f"  FAIL {res.case_id}: score={res.score:.3f} err={res.error}")
        return 0

    if args.command == "compare":
        store = EvalStore(settings.db_path)
        if args.latest == 2:
            runs = store.list_runs()
            if len(runs) < 2:
                print("Need at least 2 saved runs to compare.", file=sys.stderr)
                return 1
            cand_id = runs[0].run_id
            base_id = runs[1].run_id
        elif args.baseline and args.candidate:
            base_id = args.baseline
            cand_id = args.candidate
        else:
            print("Provide --latest 2 or both --baseline and --candidate.", file=sys.stderr)
            return 1

        base = store.get_run(base_id)
        cand = store.get_run(cand_id)
        if base is None or cand is None:
            print("Baseline or candidate run not found.", file=sys.stderr)
            return 1
        diff = compare_runs(base, cand)
        print(diff.markdown_report)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
