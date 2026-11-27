"""SQLite persistence for evaluation runs and case results."""

import json
from pathlib import Path
import sqlite3
import uuid

from eval_harness.types import EvalCaseResult, EvalRunReport, EvalRunSummary


class EvalStore:
    """Stores and retrieves evaluation runs in a local SQLite database."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def init_schema(self) -> None:
        """Create eval_runs and eval_case_results tables if absent."""
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS eval_runs (
                    run_id TEXT PRIMARY KEY,
                    suite_name TEXT NOT NULL,
                    model TEXT NOT NULL,
                    prompt_version TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    case_count INTEGER NOT NULL,
                    passed_count INTEGER NOT NULL,
                    mean_score REAL NOT NULL,
                    p50_latency_ms INTEGER NOT NULL,
                    p95_latency_ms INTEGER NOT NULL,
                    total_prompt_tokens INTEGER NOT NULL,
                    total_completion_tokens INTEGER NOT NULL,
                    total_cost_usd REAL NOT NULL,
                    aborted_by_budget INTEGER NOT NULL,
                    extra_metrics_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS eval_case_results (
                    id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL REFERENCES eval_runs(run_id) ON DELETE CASCADE,
                    case_id TEXT NOT NULL,
                    passed INTEGER NOT NULL,
                    score REAL NOT NULL,
                    field_scores_json TEXT NOT NULL,
                    predicted_json TEXT NOT NULL,
                    expected_json TEXT NOT NULL,
                    latency_ms INTEGER NOT NULL,
                    prompt_tokens INTEGER NOT NULL,
                    completion_tokens INTEGER NOT NULL,
                    cost_usd REAL NOT NULL,
                    error TEXT,
                    tags_json TEXT NOT NULL
                );
                """
            )

    def save_run(self, report: EvalRunReport) -> None:
        """Persist an evaluation run summary and all case results."""
        self.init_schema()
        s = report.summary
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO eval_runs (
                    run_id, suite_name, model, prompt_version, mode,
                    case_count, passed_count, mean_score,
                    p50_latency_ms, p95_latency_ms,
                    total_prompt_tokens, total_completion_tokens,
                    total_cost_usd, aborted_by_budget, extra_metrics_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    s.run_id,
                    s.suite_name,
                    s.model,
                    s.prompt_version,
                    s.mode,
                    s.case_count,
                    s.passed_count,
                    s.mean_score,
                    s.p50_latency_ms,
                    s.p95_latency_ms,
                    s.total_prompt_tokens,
                    s.total_completion_tokens,
                    s.total_cost_usd,
                    1 if s.aborted_by_budget else 0,
                    json.dumps(s.extra_metrics),
                    s.created_at,
                ),
            )
            for res in report.results:
                conn.execute(
                    """
                    INSERT INTO eval_case_results (
                        id, run_id, case_id, passed, score,
                        field_scores_json, predicted_json, expected_json,
                        latency_ms, prompt_tokens, completion_tokens,
                        cost_usd, error, tags_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        uuid.uuid4().hex,
                        s.run_id,
                        res.case_id,
                        1 if res.passed else 0,
                        res.score,
                        json.dumps(res.field_scores),
                        json.dumps(res.predicted),
                        json.dumps(res.expected),
                        res.latency_ms,
                        res.prompt_tokens,
                        res.completion_tokens,
                        res.cost_usd,
                        res.error,
                        json.dumps(res.tags),
                    ),
                )

    def _row_to_summary(self, row: sqlite3.Row) -> EvalRunSummary:
        return EvalRunSummary(
            run_id=row["run_id"],
            suite_name=row["suite_name"],
            model=row["model"],
            prompt_version=row["prompt_version"],
            mode=row["mode"],
            case_count=row["case_count"],
            passed_count=row["passed_count"],
            mean_score=row["mean_score"],
            p50_latency_ms=row["p50_latency_ms"],
            p95_latency_ms=row["p95_latency_ms"],
            total_prompt_tokens=row["total_prompt_tokens"],
            total_completion_tokens=row["total_completion_tokens"],
            total_cost_usd=row["total_cost_usd"],
            aborted_by_budget=bool(row["aborted_by_budget"]),
            extra_metrics=json.loads(row["extra_metrics_json"]),
            created_at=row["created_at"],
        )

    def list_runs(self, suite_name: str | None = None) -> list[EvalRunSummary]:
        """List stored evaluation runs ordered newest first."""
        self.init_schema()
        with self._connect() as conn:
            if suite_name:
                rows = conn.execute(
                    "SELECT * FROM eval_runs WHERE suite_name = ? ORDER BY created_at DESC, rowid DESC",
                    (suite_name,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM eval_runs ORDER BY created_at DESC, rowid DESC"
                ).fetchall()
        return [self._row_to_summary(r) for r in rows]

    def get_run(self, run_id: str) -> EvalRunReport | None:
        """Fetch a stored evaluation run and its per-case results."""
        self.init_schema()
        with self._connect() as conn:
            run_row = conn.execute(
                "SELECT * FROM eval_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            if run_row is None:
                return None
            case_rows = conn.execute(
                "SELECT * FROM eval_case_results WHERE run_id = ? ORDER BY rowid ASC",
                (run_id,),
            ).fetchall()

        results = [
            EvalCaseResult(
                case_id=r["case_id"],
                passed=bool(r["passed"]),
                score=r["score"],
                field_scores=json.loads(r["field_scores_json"]),
                predicted=json.loads(r["predicted_json"]),
                expected=json.loads(r["expected_json"]),
                latency_ms=r["latency_ms"],
                prompt_tokens=r["prompt_tokens"],
                completion_tokens=r["completion_tokens"],
                cost_usd=r["cost_usd"],
                error=r["error"],
                tags=json.loads(r["tags_json"]),
            )
            for r in case_rows
        ]
        return EvalRunReport(summary=self._row_to_summary(run_row), results=results)
