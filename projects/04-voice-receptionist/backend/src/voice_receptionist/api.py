"""FastAPI backend for the Voice Receptionist."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from eval_harness import EvalStore, compare_runs
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from voice_receptionist.agent import (
    MODEL_MAP,
    SUPPORTED_CHAT_MODELS,
    MockReceptionist,
    OpenRouterReceptionist,
    ReceptionistError,
    ReceptionistProtocol,
    handle_turn,
)
from voice_receptionist.config import Settings, load_settings
from voice_receptionist.eval_suite import SUITE_NAME, run_receptionist_eval
from voice_receptionist.models import EvalRunRequest, TurnRequest
from voice_receptionist.store import ReceptionistStore
from voice_receptionist import tts as tts_module


def _get_agent(settings: Settings) -> ReceptionistProtocol:
    if settings.openrouter_api_key:
        return OpenRouterReceptionist(
            api_key=settings.openrouter_api_key,
            prompts_dir=settings.prompts_dir,
        )
    return MockReceptionist()


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or load_settings()
    store = ReceptionistStore(cfg.db_path)
    eval_store = EvalStore(cfg.db_path)
    shared_agent = _get_agent(cfg)

    app = FastAPI(title="Voice Receptionist", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5176",
            "http://127.0.0.1:5176",
            "http://localhost:8004",
            "http://127.0.0.1:8004",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        calls_n, appts_n, esc_n = store.counts()
        return {
            "status": "ok",
            "openrouter_configured": bool(cfg.openrouter_api_key),
            "default_model": cfg.default_model,
            "call_count": calls_n,
            "active_appointment_count": appts_n,
            "escalation_count": esc_n,
        }

    @app.get("/api/models")
    def list_models() -> dict[str, Any]:
        return {
            "default_model": cfg.default_model,
            "models": [m.model_dump(mode="json") for m in SUPPORTED_CHAT_MODELS],
        }

    @app.get("/api/voices")
    def list_voices() -> dict[str, Any]:
        return {
            "default_voice": tts_module.DEFAULT_VOICE,
            "voices": list(tts_module.SUPPORTED_VOICES),
        }

    @app.post("/api/tts")
    async def synthesize_tts(req: tts_module.TTSRequest) -> Response:
        try:
            audio = await tts_module.synthesize_speech_mp3(req.text, req.voice)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except tts_module.TTSError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return Response(
            content=audio,
            media_type="audio/mpeg",
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/calls/turn")
    def post_turn(req: TurnRequest) -> dict[str, Any]:
        model = req.model or cfg.default_model
        if model not in MODEL_MAP:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported model '{model}'. Allowed: {', '.join(MODEL_MAP)}.",
            )
        try:
            turn = handle_turn(
                store=store,
                agent=shared_agent,
                user_text=req.user_text,
                model=model,
                call_id=req.call_id,
                max_cost_usd=req.max_cost_usd,
            )
        except ReceptionistError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return turn.model_dump(mode="json")

    @app.get("/api/calls")
    def list_calls(limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
        return {"calls": [c.model_dump(mode="json") for c in store.list_calls(limit=limit)]}

    @app.get("/api/calls/{call_id}")
    def get_call(call_id: str) -> dict[str, Any]:
        detail = store.get_call(call_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="Call not found.")
        return detail.model_dump(mode="json")

    @app.delete("/api/calls/{call_id}")
    def delete_call(call_id: str) -> dict[str, Any]:
        if not store.delete_call(call_id):
            raise HTTPException(status_code=404, detail="Call not found.")
        return {"deleted": True, "call_id": call_id}

    @app.get("/api/appointments")
    def list_appointments() -> dict[str, Any]:
        return {
            "appointments": [a.model_dump(mode="json") for a in store.list_appointments()]
        }

    @app.delete("/api/appointments/{confirmation_code}")
    def cancel_appointment_route(confirmation_code: str) -> dict[str, Any]:
        appt = store.cancel_appointment(confirmation_code)
        if appt is None:
            raise HTTPException(status_code=404, detail="Active appointment not found.")
        return appt.model_dump(mode="json")

    @app.get("/api/escalations")
    def list_escalations() -> dict[str, Any]:
        return {
            "escalations": [e.model_dump(mode="json") for e in store.list_escalations()]
        }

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
            report = run_receptionist_eval(
                cfg,
                model=model,
                mode=req.mode,
                max_cost_usd=req.max_cost_usd,
            )
        except ReceptionistError as exc:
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
