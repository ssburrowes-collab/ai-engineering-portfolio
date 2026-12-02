"""FastAPI backend for the Research Assistant."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from eval_harness import EvalStore, compare_runs
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from research_assistant.agent import run_research
from research_assistant.config import Settings, load_settings
from research_assistant.eval_suite import SUITE_NAME, run_research_eval
from research_assistant.models import EvalRunRequest, ResearchRequest
from research_assistant.planner import (
    SUPPORTED_CHAT_MODELS,
    MockPlanner,
    OpenRouterPlanner,
    PlannerProtocol,
    PlanningError,
)
from research_assistant.searcher import CorpusSearcher, SearcherProtocol, WebSearcher
from research_assistant.store import ResearchStore
from research_assistant.synthesizer import (
    MockSynthesizer,
    OpenRouterSynthesizer,
    SynthesisError,
    SynthesizerProtocol,
)


def _get_planner(settings: Settings) -> PlannerProtocol:
    if settings.openrouter_api_key:
        return OpenRouterPlanner(
            api_key=settings.openrouter_api_key,
            prompts_dir=settings.prompts_dir,
        )
    return MockPlanner()


def _get_synthesizer(settings: Settings) -> SynthesizerProtocol:
    if settings.openrouter_api_key:
        return OpenRouterSynthesizer(
            api_key=settings.openrouter_api_key,
            prompts_dir=settings.prompts_dir,
        )
    return MockSynthesizer()


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or load_settings()
    store = ResearchStore(cfg.db_path)
    store.init_schema()
    eval_store = EvalStore(cfg.db_path)

    app = FastAPI(title="Research Assistant", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5175",
            "http://127.0.0.1:5175",
            "http://localhost:8003",
            "http://127.0.0.1:8003",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "openrouter_configured": bool(cfg.openrouter_api_key),
            "default_model": cfg.default_model,
            "run_count": store.count_runs(),
        }

    @app.get("/api/models")
    def list_models() -> dict[str, Any]:
        return {
            "default_model": cfg.default_model,
            "models": [m.model_dump(mode="json") for m in SUPPORTED_CHAT_MODELS],
        }

    @app.post("/api/research")
    def start_research(req: ResearchRequest) -> dict[str, Any]:
        searcher: SearcherProtocol
        if req.search_mode == "web":
            searcher = WebSearcher()
        else:
            try:
                searcher = CorpusSearcher(cfg.dataset_dir)
            except FileNotFoundError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc

        planner = _get_planner(cfg)
        synthesizer = _get_synthesizer(cfg)
        model = req.model or cfg.default_model
        try:
            record = run_research(
                topic=req.topic,
                searcher=searcher,
                planner=planner,
                synthesizer=synthesizer,
                search_mode=req.search_mode,
                depth=req.depth,
                model=model,
                max_subquestions=req.max_subquestions,
                max_sources=req.max_sources,
                max_cost_usd=req.max_cost_usd,
            )
        except (PlanningError, SynthesisError) as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        store.save_run(record)
        return record.model_dump(mode="json")

    @app.get("/api/research/runs")
    def list_research_runs(limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
        return {"runs": store.list_runs(limit=limit)}

    @app.get("/api/research/runs/{run_id}")
    def get_research_run(run_id: str) -> dict[str, Any]:
        rec = store.get_run(run_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="Research run not found.")
        return rec.model_dump(mode="json")

    @app.delete("/api/research/runs/{run_id}")
    def delete_research_run(run_id: str) -> dict[str, Any]:
        if not store.delete_run(run_id):
            raise HTTPException(status_code=404, detail="Research run not found.")
        return {"deleted": True, "run_id": run_id}

    @app.get("/api/evals/runs")
    def list_eval_runs(limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
        runs = [r.model_dump(mode="json") for r in eval_store.list_runs(suite_name=SUITE_NAME)[:limit]]
        return {"runs": runs}

    @app.post("/api/evals/runs")
    def trigger_eval_run(req: EvalRunRequest) -> dict[str, Any]:
        if req.mode == "live" and not cfg.openrouter_api_key:
            raise HTTPException(
                status_code=400,
                detail="OPENROUTER_API_KEY is not configured for live eval runs.",
            )
        model = req.model or cfg.default_model
        try:
            report = run_research_eval(
                cfg,
                model=model,
                mode=req.mode,
                depth=req.depth,
                max_cost_usd=req.max_cost_usd,
            )
        except (PlanningError, SynthesisError) as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return report.model_dump(mode="json")

    @app.get("/api/evals/runs/{run_id}")
    def get_eval_run(run_id: str) -> dict[str, Any]:
        report = eval_store.get_run(run_id)
        if report is None:
            raise HTTPException(status_code=404, detail="Eval run not found.")
        return report.model_dump(mode="json")

    @app.get("/api/evals/compare")
    def compare_eval_runs(
        baseline: str = Query(...),
        candidate: str = Query(...),
    ) -> dict[str, Any]:
        base = eval_store.get_run(baseline)
        cand = eval_store.get_run(candidate)
        if base is None or cand is None:
            raise HTTPException(status_code=404, detail="One or both eval runs not found.")
        return compare_runs(base, cand).model_dump(mode="json")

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
