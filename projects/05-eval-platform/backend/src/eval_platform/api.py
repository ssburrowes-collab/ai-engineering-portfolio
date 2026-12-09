"""FastAPI backend for the unified Evaluation & Regression Gate Platform."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from eval_harness import compare_runs
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from eval_platform.config import Settings, load_settings
from eval_platform.experiments import SUITE_NAME, load_ab_cases, run_prompt_ab_eval
from eval_platform.gates import evaluate_regression_gate
from eval_platform.graders import MODEL_MAP, SUPPORTED_CHAT_MODELS
from eval_platform.models import ExperimentRunRequest, GateEvaluateRequest
from eval_platform.registry import EvalRegistry


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or load_settings()
    registry = EvalRegistry(cfg)

    app = FastAPI(title="Evaluation Platform", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5177",
            "http://127.0.0.1:5177",
            "http://localhost:8005",
            "http://127.0.0.1:8005",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        overview = registry.list_overview()
        return {
            "status": "ok",
            "openrouter_configured": bool(cfg.openrouter_api_key),
            "default_model": cfg.default_model,
            "project_count": len(overview),
            "total_runs": sum(o.run_count for o in overview),
        }

    @app.get("/api/models")
    def list_models() -> dict[str, Any]:
        return {
            "default_model": cfg.default_model,
            "models": [m.model_dump(mode="json") for m in SUPPORTED_CHAT_MODELS],
        }

    @app.get("/api/projects/overview")
    def projects_overview() -> dict[str, Any]:
        return {"projects": [o.model_dump(mode="json") for o in registry.list_overview()]}

    @app.get("/api/runs")
    def list_runs(
        project_id: str | None = Query(default=None),
        limit: int = Query(50, ge=1, le=200),
    ) -> dict[str, Any]:
        try:
            runs = registry.list_runs(project_id=project_id, limit=limit)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"runs": runs}

    @app.get("/api/runs/{project_id}/{run_id}")
    def get_run(project_id: str, run_id: str) -> dict[str, Any]:
        try:
            report = registry.get_run(project_id, run_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if report is None:
            raise HTTPException(status_code=404, detail="Eval run not found.")
        return report.model_dump(mode="json")

    @app.get("/api/compare")
    def compare(
        project_id: str = Query(...),
        baseline: str = Query(...),
        candidate: str = Query(...),
    ) -> dict[str, Any]:
        try:
            base = registry.get_run(project_id, baseline)
            cand = registry.get_run(project_id, candidate)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if base is None or cand is None:
            raise HTTPException(status_code=404, detail="One or both eval runs not found.")
        return compare_runs(base, cand).model_dump(mode="json")

    @app.post("/api/gates/evaluate")
    def evaluate_gate(req: GateEvaluateRequest) -> dict[str, Any]:
        try:
            base = registry.get_run(req.project_id, req.baseline_run_id)
            cand = registry.get_run(req.project_id, req.candidate_run_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if base is None or cand is None:
            raise HTTPException(status_code=404, detail="One or both eval runs not found.")
        return evaluate_regression_gate(base, cand, req.policy).model_dump(mode="json")

    @app.get("/api/experiments/config")
    def experiment_config() -> dict[str, Any]:
        prompts: dict[str, str] = {}
        for name in ("v1_naive", "v2_structured"):
            p = cfg.prompts_dir / f"{name}.txt"
            prompts[name] = p.read_text(encoding="utf-8").strip() if p.exists() else ""
        cases_out: list[dict[str, Any]] = []
        if (cfg.dataset_dir / "golden_cases.json").exists():
            for c in load_ab_cases(cfg.dataset_dir):
                cases_out.append(
                    {
                        "case_id": c.case_id,
                        "ticket": c.input_ref,
                        "expected_priority": c.expected.get("expected_priority", ""),
                        "expected_owner": c.expected.get("expected_owner", ""),
                        "required_terms": c.expected.get("required_terms", []),
                        "rubric": c.expected.get("rubric", ""),
                    }
                )
        return {
            "suite_name": SUITE_NAME,
            "prompts": prompts,
            "scoring_weights": {
                "schema_validity": 0.35,
                "routing_accuracy": 0.35,
                "term_coverage": 0.20,
                "rubric_score": 0.10,
                "pass_threshold": 0.80,
            },
            "cases": cases_out,
        }

    @app.post("/api/experiments/run")
    def run_experiment(req: ExperimentRunRequest) -> dict[str, Any]:
        if req.mode == "live" and not cfg.openrouter_api_key:
            raise HTTPException(
                status_code=400,
                detail="OPENROUTER_API_KEY is not configured for live experiments.",
            )
        model = req.model or cfg.default_model
        if model not in MODEL_MAP:
            raise HTTPException(status_code=400, detail=f"Unsupported model '{model}'.")
        try:
            report = run_prompt_ab_eval(
                cfg,
                model=model,
                prompt_version=req.prompt_version,
                mode=req.mode,
                use_llm_judge=req.use_llm_judge,
                max_cost_usd=req.max_cost_usd,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return report.model_dump(mode="json")

    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
    def api_not_found(path: str) -> None:
        raise HTTPException(status_code=404, detail=f"Unknown API endpoint: /api/{path}")

    dist_dir = Path(cfg.frontend_dist_dir)
    if dist_dir.exists() and (dist_dir / "index.html").exists():
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str) -> FileResponse:
            candidate = (dist_dir / full_path).resolve()
            if full_path and candidate.is_file() and dist_dir.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(dist_dir / "index.html")

    return app


app = create_app()
