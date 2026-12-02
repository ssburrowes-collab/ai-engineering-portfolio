import importlib.util
from pathlib import Path
from fastapi.testclient import TestClient

from document_assistant.api import create_app
from document_assistant.config import Settings


def _generate_demo_dataset(ds_dir: Path) -> None:
    path = Path(__file__).resolve().parents[2] / "dataset" / "generate_corpus.py"
    spec = importlib.util.spec_from_file_location("generate_corpus", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    mod.generate_company_corpus(ds_dir, seed=42)


def _make_client(tmp_path: Path, with_dist: bool = False) -> TestClient:
    ds_dir = tmp_path / "dataset"
    _generate_demo_dataset(ds_dir)
    dist_dir = tmp_path / "dist"
    if with_dist:
        dist_dir.mkdir(parents=True, exist_ok=True)
        (dist_dir / "index.html").write_text("<html><body>RAG SPA</body></html>", encoding="utf-8")
    settings = Settings(
        openrouter_api_key="",
        default_model="google/gemini-2.5-flash",
        embedding_model="openai/text-embedding-3-small",
        db_path=tmp_path / "rag.db",
        uploads_dir=tmp_path / "uploads",
        dataset_dir=ds_dir,
        prompts_dir=Path(__file__).resolve().parents[1] / "prompts",
        frontend_dist_dir=dist_dir,
        eval_max_cost_usd=0.25,
    )
    return TestClient(create_app(settings))


def test_health_and_models(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    body = r_health.json()
    assert body["status"] == "ok"
    assert body["openrouter_configured"] is False

    r_models = client.get("/api/models")
    assert r_models.status_code == 200
    assert len(r_models.json()["models"]) >= 3


def test_document_upload_list_chunks_and_delete(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    r_up = client.post(
        "/api/documents/upload",
        files={"file": ("policy.md", b"# Policy\n\nPTO is 20 days per year.", "text/markdown")},
        data={"chunk_strategy": "paragraph"},
    )
    assert r_up.status_code == 200
    doc = r_up.json()
    doc_id = doc["id"]
    assert doc["filename"] == "policy.md"

    r_list = client.get("/api/documents")
    assert r_list.status_code == 200
    assert len(r_list.json()["documents"]) == 1

    r_chunks = client.get(f"/api/documents/{doc_id}/chunks")
    assert r_chunks.status_code == 200
    assert len(r_chunks.json()["chunks"]) >= 1

    r_del = client.delete(f"/api/documents/{doc_id}")
    assert r_del.status_code == 200
    assert client.get("/api/documents").json()["documents"] == []


def test_load_demo_ask_and_conversations(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    r_demo = client.post("/api/documents/load-demo")
    assert r_demo.status_code == 200
    assert r_demo.json()["loaded_count"] == 6

    r_demo_skip = client.post("/api/documents/load-demo")
    assert r_demo_skip.status_code == 200
    assert r_demo_skip.json()["loaded_count"] == 0

    r_demo_replace = client.post("/api/documents/load-demo?replace=true")
    assert r_demo_replace.status_code == 200
    assert r_demo_replace.json()["loaded_count"] == 6

    r_ask = client.post(
        "/api/ask",
        json={
            "question": "How many days of PTO do full-time employees accrue?",
            "retrieval_mode": "hybrid",
            "top_k": 5,
        },
    )
    assert r_ask.status_code == 200
    ans = r_ask.json()
    assert ans["conversation_id"]
    assert len(ans["retrieved_chunks"]) > 0

    r_convs = client.get("/api/conversations")
    assert r_convs.status_code == 200
    assert len(r_convs.json()["conversations"]) == 1

    r_conv = client.get(f"/api/conversations/{ans['conversation_id']}")
    assert r_conv.status_code == 200
    assert len(r_conv.json()["messages"]) == 1


def test_evals_endpoints_and_spa_fallback(tmp_path: Path) -> None:
    client = _make_client(tmp_path, with_dist=True)

    r_run1 = client.post(
        "/api/evals/runs",
        json={"mode": "mock", "retrieval_mode": "bm25", "max_cost_usd": 0.25},
    )
    assert r_run1.status_code == 200
    run1_id = r_run1.json()["summary"]["run_id"]

    r_run2 = client.post(
        "/api/evals/runs",
        json={"mode": "mock", "retrieval_mode": "hybrid", "max_cost_usd": 0.25},
    )
    assert r_run2.status_code == 200
    run2_id = r_run2.json()["summary"]["run_id"]

    r_list = client.get("/api/evals/runs")
    assert r_list.status_code == 200
    assert len(r_list.json()["runs"]) == 2

    r_get = client.get(f"/api/evals/runs/{run1_id}")
    assert r_get.status_code == 200
    assert r_get.json()["summary"]["run_id"] == run1_id

    r_cmp = client.get(f"/api/evals/compare?baseline={run1_id}&candidate={run2_id}")
    assert r_cmp.status_code == 200
    assert r_cmp.json()["baseline"]["run_id"] == run1_id

    r_spa = client.get("/")
    assert r_spa.status_code == 200
    assert "RAG SPA" in r_spa.text

    r_missing = client.get("/api/nonexistent")
    assert r_missing.status_code == 404
