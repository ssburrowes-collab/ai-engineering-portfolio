"""Multi-project EvalStore registry aggregating Builds 1 through 5."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from eval_harness import EvalRunReport, EvalRunSummary, EvalStore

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
                runs = EvalStore(db_path).list_runs()
            except Exception:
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
                runs: list[EvalRunSummary] = EvalStore(db_path).list_runs()
            except Exception:
                continue
            for r in runs:
                item = r.model_dump(mode="json")
                item["project_id"] = pid
                item["project_label"] = PROJECT_MAP[pid].label
                combined.append(item)
        combined.sort(key=lambda x: str(x.get("created_at", "")), reverse=True)
        return combined[:limit]

    def get_run(self, project_id: str, run_id: str) -> EvalRunReport | None:
        db_path = self.db_path_for(project_id)
        if not db_path.exists():
            return None
        return EvalStore(db_path).get_run(run_id)
