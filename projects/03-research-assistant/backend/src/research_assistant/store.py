"""SQLite persistence for research runs, fetched sources, and agent trace steps."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from research_assistant.models import (
    FetchedSource,
    ResearchReport,
    ResearchRunRecord,
    TraceStep,
)


class ResearchStore:
    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def init_schema(self) -> None:
        with closing(self._connect()) as conn:
            with conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS research_runs (
                        run_id TEXT PRIMARY KEY,
                        topic TEXT NOT NULL,
                        search_mode TEXT NOT NULL,
                        depth TEXT NOT NULL,
                        model TEXT NOT NULL,
                        subquestions_json TEXT NOT NULL,
                        report_json TEXT NOT NULL,
                        budget_exceeded INTEGER NOT NULL,
                        total_latency_ms INTEGER NOT NULL,
                        total_prompt_tokens INTEGER NOT NULL,
                        total_completion_tokens INTEGER NOT NULL,
                        total_cost_usd REAL NOT NULL,
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS research_sources (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        run_id TEXT NOT NULL REFERENCES research_runs(run_id) ON DELETE CASCADE,
                        source_id TEXT NOT NULL,
                        source_index INTEGER NOT NULL,
                        title TEXT NOT NULL,
                        url TEXT NOT NULL,
                        snippet TEXT NOT NULL,
                        content TEXT NOT NULL,
                        subquestion TEXT NOT NULL,
                        status TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS research_trace_steps (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        run_id TEXT NOT NULL REFERENCES research_runs(run_id) ON DELETE CASCADE,
                        step_order INTEGER NOT NULL,
                        stage TEXT NOT NULL,
                        status TEXT NOT NULL,
                        detail TEXT NOT NULL,
                        latency_ms INTEGER NOT NULL,
                        prompt_tokens INTEGER NOT NULL,
                        completion_tokens INTEGER NOT NULL,
                        cost_usd REAL NOT NULL
                    );
                    """
                )

    def save_run(self, record: ResearchRunRecord) -> None:
        self.init_schema()
        with closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO research_runs (
                        run_id, topic, search_mode, depth, model,
                        subquestions_json, report_json, budget_exceeded,
                        total_latency_ms, total_prompt_tokens, total_completion_tokens,
                        total_cost_usd, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.run_id,
                        record.topic,
                        record.search_mode,
                        record.depth,
                        record.model,
                        json.dumps(record.subquestions),
                        record.report.model_dump_json(),
                        1 if record.budget_exceeded else 0,
                        record.total_latency_ms,
                        record.total_prompt_tokens,
                        record.total_completion_tokens,
                        record.total_cost_usd,
                        record.created_at,
                    ),
                )
                conn.execute("DELETE FROM research_sources WHERE run_id = ?", (record.run_id,))
                for src in record.sources:
                    conn.execute(
                        """
                        INSERT INTO research_sources (
                            run_id, source_id, source_index, title, url,
                            snippet, content, subquestion, status
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            record.run_id,
                            src.source_id,
                            src.index,
                            src.title,
                            src.url,
                            src.snippet,
                            src.content,
                            src.subquestion,
                            src.status,
                        ),
                    )
                conn.execute("DELETE FROM research_trace_steps WHERE run_id = ?", (record.run_id,))
                for idx, step in enumerate(record.trace):
                    conn.execute(
                        """
                        INSERT INTO research_trace_steps (
                            run_id, step_order, stage, status, detail,
                            latency_ms, prompt_tokens, completion_tokens, cost_usd
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            record.run_id,
                            idx,
                            step.stage,
                            step.status,
                            step.detail,
                            step.latency_ms,
                            step.prompt_tokens,
                            step.completion_tokens,
                            step.cost_usd,
                        ),
                    )

    def list_runs(self, limit: int = 50) -> list[dict[str, object]]:
        self.init_schema()
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT run_id, topic, search_mode, depth, model,
                       budget_exceeded, total_latency_ms, total_cost_usd, created_at
                FROM research_runs
                ORDER BY created_at DESC, rowid DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            {
                "run_id": r["run_id"],
                "topic": r["topic"],
                "search_mode": r["search_mode"],
                "depth": r["depth"],
                "model": r["model"],
                "budget_exceeded": bool(r["budget_exceeded"]),
                "total_latency_ms": int(r["total_latency_ms"]),
                "total_cost_usd": float(r["total_cost_usd"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def get_run(self, run_id: str) -> ResearchRunRecord | None:
        self.init_schema()
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM research_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            if row is None:
                return None
            src_rows = conn.execute(
                "SELECT * FROM research_sources WHERE run_id = ? ORDER BY source_index ASC",
                (run_id,),
            ).fetchall()
            trace_rows = conn.execute(
                "SELECT * FROM research_trace_steps WHERE run_id = ? ORDER BY step_order ASC",
                (run_id,),
            ).fetchall()

        sources = [
            FetchedSource(
                source_id=r["source_id"],
                index=int(r["source_index"]),
                title=r["title"],
                url=r["url"],
                snippet=r["snippet"],
                content=r["content"],
                subquestion=r["subquestion"],
                status=r["status"],
            )
            for r in src_rows
        ]
        trace = [
            TraceStep(
                stage=r["stage"],
                status=r["status"],
                detail=r["detail"],
                latency_ms=int(r["latency_ms"]),
                prompt_tokens=int(r["prompt_tokens"]),
                completion_tokens=int(r["completion_tokens"]),
                cost_usd=float(r["cost_usd"]),
            )
            for r in trace_rows
        ]
        return ResearchRunRecord(
            run_id=row["run_id"],
            topic=row["topic"],
            search_mode=row["search_mode"],
            depth=row["depth"],
            model=row["model"],
            subquestions=json.loads(row["subquestions_json"]),
            sources=sources,
            report=ResearchReport.model_validate_json(row["report_json"]),
            trace=trace,
            budget_exceeded=bool(row["budget_exceeded"]),
            total_latency_ms=int(row["total_latency_ms"]),
            total_prompt_tokens=int(row["total_prompt_tokens"]),
            total_completion_tokens=int(row["total_completion_tokens"]),
            total_cost_usd=float(row["total_cost_usd"]),
            created_at=row["created_at"],
        )

    def delete_run(self, run_id: str) -> bool:
        self.init_schema()
        with closing(self._connect()) as conn:
            with conn:
                cur = conn.execute("DELETE FROM research_runs WHERE run_id = ?", (run_id,))
                return cur.rowcount > 0

    def count_runs(self) -> int:
        self.init_schema()
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM research_runs").fetchone()
            return int(row["n"]) if row else 0
