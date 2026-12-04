"""Multi-project read-only EvalStore registry aggregating Builds 1 through 5."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from eval_harness import EvalCaseResult, EvalRunReport, EvalRunSummary

from eval_platform.config import Settings
from eval_platform.models import ProjectEvalOverview


@dataclass(frozen=True)
class ProjectSpec:
    project_id: str
    label: str
    suite_name: str
    db_rel_path: str


PORTFOLIO_PROJECTS: list[ProjectSpec] = [
    ProjectSpec(
        project_id="01-invoice-processor",
        label="Build 1: Invoice Processor",
        suite_name="invoice-golden-v1",
        db_rel_path="projects/01-invoice-processor/data/invoices.db",
    ),
    ProjectSpec(
        project_id="02-document-assistant",
        label="Build 2: Document Assistant (RAG)",
        suite_name="rag-golden-v1",
        db_rel_path="projects/02-document-assistant/data/rag.db",
    ),
    ProjectSpec(
        project_id="03-research-assistant",
        label="Build 3: Research Assistant",
        suite_name="research-golden-v1",
        db_rel_path="projects/03-research-assistant/data/research.db",
    ),
    ProjectSpec(
        project_id="04-voice-receptionist",
        label="Build 4: Voice Receptionist",
        suite_name="receptionist-golden-v1",
        db_rel_path="projects/04-voice-receptionist/data/receptionist.db",
    ),
    ProjectSpec(
        project_id="05-eval-platform",
        label="Build 5: Prompt A/B Lab",
        suite_name="prompt-ab-golden-v1",
        db_rel_path="projects/05-eval-platform/data/eval_platform.db",
    ),
]

PROJECT_MAP: dict[str, ProjectSpec] = {p.project_id: p for p in PORTFOLIO_PROJECTS}


def _connect_readonly(db_path: Path) -> sqlite3.Connection:
    uri = f"file:{db_path.resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _row_to_summary(row: sqlite3.Row) -> EvalRunSummary:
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


def _parse_created_at(value: object) -> float:
    raw = str(value or "").strip()
    if not raw:
        return 0.0
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return 0.0


class EvalRegistry:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def db_path_for(self, project_id: str) -> Path:
        if project_id == "05-eval-platform":
            return self.settings.db_path
        spec = PROJECT_MAP.get(project_id)
        if spec is None:
            raise KeyError(f"Unknown project_id '{project_id}'.")
        return self.settings.repo_root / spec.db_rel_path

    def _read_runs(self, db_path: Path) -> list[EvalRunSummary]:
        if not db_path.exists():
            return []
        try:
            with _connect_readonly(db_path) as conn:
                rows = conn.execute(
                    "SELECT * FROM eval_runs ORDER BY created_at DESC, rowid DESC"
                ).fetchall()
            return [_row_to_summary(r) for r in rows]
        except sqlite3.OperationalError as exc:
            if "no such table" in str(exc).lower():
                return []
            raise

    def list_overview(self) -> list[ProjectEvalOverview]:
        out: list[ProjectEvalOverview] = []
        for spec in PORTFOLIO_PROJECTS:
            db_path = self.db_path_for(spec.project_id)
            if not db_path.exists():
                out.append(
                    ProjectEvalOverview(
                        project_id=spec.project_id,
                        label=spec.label,
                        suite_name=spec.suite_name,
                        db_exists=False,
                        run_count=0,
                        latest_run=None,
                    )
                )
                continue
            try:
                runs = self._read_runs(db_path)
            except sqlite3.Error:
                runs = []
            out.append(
                ProjectEvalOverview(
                    project_id=spec.project_id,
                    label=spec.label,
                    suite_name=spec.suite_name,
                    db_exists=True,
                    run_count=len(runs),
                    latest_run=runs[0] if runs else None,
                )
            )
        return out

    def list_runs(self, project_id: str | None = None, limit: int = 50) -> list[dict[str, object]]:
        pids = [project_id] if project_id else [p.project_id for p in PORTFOLIO_PROJECTS]
        combined: list[dict[str, object]] = []
        for pid in pids:
            if pid not in PROJECT_MAP:
                raise KeyError(f"Unknown project_id '{pid}'.")
            db_path = self.db_path_for(pid)
            if not db_path.exists():
                continue
            try:
                runs = self._read_runs(db_path)
            except sqlite3.Error:
                continue
            for r in runs:
                item = r.model_dump(mode="json")
                item["project_id"] = pid
                item["project_label"] = PROJECT_MAP[pid].label
                combined.append(item)
        combined.sort(key=lambda x: _parse_created_at(x.get("created_at")), reverse=True)
        return combined[:limit]

    def get_run(self, project_id: str, run_id: str) -> EvalRunReport | None:
        db_path = self.db_path_for(project_id)
        if not db_path.exists():
            return None
        try:
            with _connect_readonly(db_path) as conn:
                run_row = conn.execute(
                    "SELECT * FROM eval_runs WHERE run_id = ?", (run_id,)
                ).fetchone()
                if run_row is None:
                    return None
                case_rows = conn.execute(
                    "SELECT * FROM eval_case_results WHERE run_id = ? ORDER BY rowid ASC",
                    (run_id,),
                ).fetchall()
        except sqlite3.OperationalError as exc:
            if "no such table" in str(exc).lower():
                return None
            raise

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
        return EvalRunReport(summary=_row_to_summary(run_row), results=results)
