import importlib.util
from pathlib import Path
from fastapi.testclient import TestClient

from research_assistant.api import create_app
from research_assistant.config import Settings


def _generate_corpus(ds_dir: Path) -> None:
    path = Path(__file__).resolve().parents[2] / "dataset" / "generate_corpus.py"
    spec = importlib.util.spec_from_file_location("generate_research_corpus", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    mod.generate_research_corpus(ds_dir, seed=42)


def _make_client(tmp_path: Path, with_dist: bool = False) -> TestClient:
    ds_dir = tmp_path / "dataset"
    _generate_corpus(ds_dir)
    dist_dir = tmp_path / "dist"
    if with_dist:
        dist_dir.mkdir(parents=True, exist_ok=True)
        (dist_dir / "index.html").write_text("<html><body>Research SPA</body></html>", encoding="utf-8")
    settings = Settings(
        openrouter_api_key="",
        default_model="openai/gpt-4o-mini",
        db_path=tmp_path / "research.db",
        dataset_dir=ds_dir,
        prompts_dir=Path(__file__).resolve().parents[1] / "prompts",
        frontend_dist_dir=dist_dir,
        eval_max_cost_usd=0.25,
    )
    return TestClient(create_app(settings))


def test_health_and_models(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    r_h = client.get("/api/health")
    assert r_h.status_code == 200
    assert r_h.json()["status"] == "ok"
    assert r_h.json()["openrouter_configured"] is False

    r_m = client.get("/api/models")
    assert r_m.status_code == 200
    assert len(r_m.json()["models"]) >= 3


def test_research_run_history_and_delete(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    r_run = client.post(
        "/api/research",
        json={
            "topic": "Utility-scale LFP battery grid storage performance",
            "search_mode": "corpus",
            "depth": "deep",
        },
    )
    assert r_run.status_code == 200
    body = r_run.json()
    run_id = body["run_id"]
    assert len(body["sources"]) >= 1
    assert body["report"]["insufficient_evidence"] is False

    r_list = client.get("/api/research/runs")
    assert r_list.status_code == 200
    assert len(r_list.json()["runs"]) == 1

    r_get = client.get(f"/api/research/runs/{run_id}")
    assert r_get.status_code == 200
    assert r_get.json()["run_id"] == run_id

    r_del = client.delete(f"/api/research/runs/{run_id}")
    assert r_del.status_code == 200
    assert client.get("/api/research/runs").json()["runs"] == []


def test_eval_endpoints_and_spa_fallback(tmp_path: Path) -> None:
    client = _make_client(tmp_path, with_dist=True)

    r1 = client.post("/api/evals/runs", json={"mode": "mock", "depth": "shallow", "max_cost_usd": 0.25})
    assert r1.status_code == 200
    id1 = r1.json()["summary"]["run_id"]

    r2 = client.post("/api/evals/runs", json={"mode": "mock", "depth": "deep", "max_cost_usd": 0.25})
    assert r2.status_code == 200
    id2 = r2.json()["summary"]["run_id"]

    assert len(client.get("/api/evals/runs").json()["runs"]) == 2
    assert client.get(f"/api/evals/runs/{id1}").status_code == 200

    r_cmp = client.get(f"/api/evals/compare?baseline={id1}&candidate={id2}")
    assert r_cmp.status_code == 200
    assert r_cmp.json()["baseline"]["run_id"] == id1

    r_spa = client.get("/")
    assert r_spa.status_code == 200
    assert "Research SPA" in r_spa.text

    assert client.get("/api/unknown").status_code == 404
