from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from eval_harness import EvalStore, compare_runs
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from document_assistant.chunker import (
    IngestionError,
    chunk_pages,
    extract_document_pages,
)
from document_assistant.config import Settings, load_settings
from document_assistant.embedder import (
    EmbedderProtocol,
    EmbeddingError,
    MockEmbedder,
    OpenRouterEmbedder,
)
from document_assistant.eval_suite import SUITE_NAME, run_rag_eval
from document_assistant.generator import (
    SUPPORTED_CHAT_MODELS,
    GenerationError,
    GeneratorProtocol,
    MockGenerator,
    OpenRouterGenerator,
    answer_question,
)
from document_assistant.retriever import retrieve_chunks
from document_assistant.store import RagStore


class AskRequest(BaseModel):
    question: str = Field(min_length=1)
    retrieval_mode: Literal["hybrid", "bm25", "vector"] = "hybrid"
    top_k: int = Field(default=5, ge=1, le=15)
    model: str | None = None
    conversation_id: str | None = None
    prompt_version: str = "rag_v1"


class EvalRunRequest(BaseModel):
    mode: Literal["mock", "live"] = "mock"
    retrieval_mode: Literal["hybrid", "bm25", "vector"] = "hybrid"
    chunk_strategy: Literal["paragraph", "fixed"] = "paragraph"
    model: str | None = None
    top_k: int = Field(default=5, ge=1, le=15)
    prompt_version: str = "rag_v1"
    max_cost_usd: float | None = Field(default=None, ge=0.0)


def _get_embedder(settings: Settings) -> EmbedderProtocol:
    if settings.openrouter_api_key:
        return OpenRouterEmbedder(
            api_key=settings.openrouter_api_key,
            model_name=settings.embedding_model,
        )
    return MockEmbedder()


def _get_generator(settings: Settings) -> GeneratorProtocol:
    if settings.openrouter_api_key:
        return OpenRouterGenerator(
            api_key=settings.openrouter_api_key,
            prompts_dir=settings.prompts_dir,
        )
    return MockGenerator()


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or load_settings()
    rag_store = RagStore(cfg.db_path)
    rag_store.init_schema()
    eval_store = EvalStore(cfg.db_path)

    app = FastAPI(title="Document Assistant (Hybrid RAG)", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5174",
            "http://127.0.0.1:5174",
            "http://localhost:8002",
            "http://127.0.0.1:8002",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        doc_count, chunk_count = rag_store.counts()
        return {
            "status": "ok",
            "openrouter_configured": bool(cfg.openrouter_api_key),
            "default_model": cfg.default_model,
            "embedding_model": cfg.embedding_model,
            "document_count": doc_count,
            "chunk_count": chunk_count,
        }

    @app.get("/api/models")
    def list_models() -> dict[str, Any]:
        return {
            "default_model": cfg.default_model,
            "embedding_model": cfg.embedding_model,
            "models": [m.model_dump(mode="json") for m in SUPPORTED_CHAT_MODELS],
        }

    @app.post("/api/documents/upload")
    def upload_document(
        file: UploadFile = File(...),
        chunk_strategy: Literal["paragraph", "fixed"] = Form("paragraph"),
        chunk_size: int = Form(800),
        chunk_overlap: int = Form(150),
    ) -> dict[str, Any]:
        raw = file.file.read()
        filename = file.filename or "untitled.txt"
        try:
            mime_type, pages = extract_document_pages(
                filename=filename,
                content=raw,
                content_type=file.content_type,
            )
            chunks = chunk_pages(
                pages,
                strategy=chunk_strategy,
                chunk_size=chunk_size,
                chunk_overlap=chunk_overlap,
            )
        except IngestionError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

        embedder = _get_embedder(cfg)
        try:
            emb_res = embedder.embed_texts([c.text for c in chunks])
        except EmbeddingError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        doc = rag_store.add_document_with_chunks(
            filename=filename,
            mime_type=mime_type,
            page_count=len(pages),
            chunk_strategy=chunk_strategy,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            embedding_model=embedder.model_name,
            chunks=chunks,
            vectors=emb_res.vectors,
        )
        return doc.model_dump(mode="json")

    @app.post("/api/documents/load-demo")
    def load_demo_corpus(
        chunk_strategy: Literal["paragraph", "fixed"] = Query("paragraph"),
        replace: bool = Query(False),
    ) -> dict[str, Any]:
        manifest_path = cfg.dataset_dir / "manifest.json"
        if not manifest_path.exists():
            raise HTTPException(status_code=404, detail="Demo corpus manifest not found.")
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid demo manifest: {exc}") from exc
        existing_by_name = {d.filename: d.id for d in rag_store.list_documents()}
        embedder = _get_embedder(cfg)
        loaded: list[dict[str, Any]] = []
        for doc_meta in manifest["documents"]:
            fname = doc_meta["filename"]
            if fname in existing_by_name:
                if not replace:
                    continue
                rag_store.delete_document(existing_by_name[fname])
            file_path = cfg.dataset_dir / doc_meta["file_path"]
            try:
                mime_type, pages = extract_document_pages(fname, file_path.read_bytes())
                chunks = chunk_pages(
                    pages,
                    strategy=chunk_strategy,
                    chunk_size=800,
                    chunk_overlap=150,
                )
            except IngestionError as exc:
                raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
            try:
                emb_res = embedder.embed_texts([c.text for c in chunks])
            except EmbeddingError as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc
            doc = rag_store.add_document_with_chunks(
                filename=fname,
                mime_type=mime_type,
                page_count=len(pages),
                chunk_strategy=chunk_strategy,
                chunk_size=800,
                chunk_overlap=150,
                embedding_model=embedder.model_name,
                chunks=chunks,
                vectors=emb_res.vectors,
            )
            loaded.append(doc.model_dump(mode="json"))
        return {"loaded_count": len(loaded), "documents": loaded}

    @app.get("/api/documents")
    def list_documents() -> dict[str, Any]:
        docs = [d.model_dump(mode="json") for d in rag_store.list_documents()]
        return {"documents": docs}

    @app.delete("/api/documents/{doc_id}")
    def delete_document(doc_id: str) -> dict[str, Any]:
        deleted = rag_store.delete_document(doc_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Document not found.")
        return {"deleted": True, "id": doc_id}

    @app.get("/api/documents/{doc_id}/chunks")
    def get_document_chunks(doc_id: str) -> dict[str, Any]:
        doc = rag_store.get_document(doc_id)
        if doc is None:
            raise HTTPException(status_code=404, detail="Document not found.")
        chunks = [c.model_dump(mode="json") for c in rag_store.get_chunks_for_document(doc_id)]
        return {"document": doc.model_dump(mode="json"), "chunks": chunks}

    @app.post("/api/ask")
    def ask(req: AskRequest) -> dict[str, Any]:
        embedder = _get_embedder(cfg)
        generator = _get_generator(cfg)
        model = req.model or cfg.default_model
        try:
            retrieval = retrieve_chunks(
                rag_store,
                embedder,
                req.question,
                mode=req.retrieval_mode,
                top_k=req.top_k,
            )
            resp = answer_question(
                question=req.question,
                retrieval=retrieval,
                generator=generator,
                model=model,
                conversation_id=req.conversation_id,
                prompt_version=req.prompt_version,
            )
        except EmbeddingError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except GenerationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        rag_store.save_message(resp)
        return resp.model_dump(mode="json")

    @app.get("/api/conversations")
    def list_conversations() -> dict[str, Any]:
        convs = [c.model_dump(mode="json") for c in rag_store.list_conversations()]
        return {"conversations": convs}

    @app.get("/api/conversations/{conversation_id}")
    def get_conversation(conversation_id: str) -> dict[str, Any]:
        conv = rag_store.get_conversation(conversation_id)
        if conv is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        summary, messages = conv
        return {
            "conversation": summary.model_dump(mode="json"),
            "messages": [m.model_dump(mode="json") for m in messages],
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
            report = run_rag_eval(
                settings=cfg,
                model=model,
                mode=req.mode,
                retrieval_mode=req.retrieval_mode,
                chunk_strategy=req.chunk_strategy,
                top_k=req.top_k,
                prompt_version=req.prompt_version,
                max_cost_usd=req.max_cost_usd,
            )
        except EmbeddingError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except (ValueError, GenerationError) as exc:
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
