import importlib.util
from pathlib import Path
from fastapi.testclient import TestClient

from eval_platform.api import create_app
from eval_platform.config import Settings


def _gen_dataset(ds_dir: Path) -> None:
    path = Path(__file__).resolve().parents[2] / "dataset" / "generate_dataset.py"
    spec = importlib.util.spec_from_file_location("generate_dataset", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    mod.generate_dataset(ds_dir, seed=42)


def _make_client(tmp_path: Path, with_dist: bool = False) -> TestClient:
    ds_dir = tmp_path / "dataset"
    _gen_dataset(ds_dir)
    dist_dir = tmp_path / "dist"
    if with_dist:
        dist_dir.mkdir(parents=True, exist_ok=True)
        (dist_dir / "index.html").write_text("<html><body>Eval Platform SPA</body></html>", encoding="utf-8")
    settings = Settings(
        repo_root=tmp_path,
        openrouter_api_key="",
        default_model="openai/gpt-4o-mini",
        db_path=tmp_path / "eval_platform.db",
        dataset_dir=ds_dir,
        prompts_dir=Path(__file__).resolve().parents[1] / "prompts",
        frontend_dist_dir=dist_dir,
        eval_max_cost_usd=0.25,
    )
    return TestClient(create_app(settings))


def test_overview_experiments_compare_gate_and_spa(tmp_path: Path) -> None:
    client = _make_client(tmp_path, with_dist=True)
    assert client.get("/api/health").status_code == 200
    assert len(client.get("/api/projects/overview").json()["projects"]) == 5
    exp_cfg = client.get("/api/experiments/config")
    assert exp_cfg.status_code == 200
    assert "v1_naive" in exp_cfg.json()["prompts"] and len(exp_cfg.json()["cases"]) == 10

    r1 = client.post("/api/experiments/run", json={"mode": "mock", "prompt_version": "v1_naive", "max_cost_usd": 0.25})
    assert r1.status_code == 200
    id1 = r1.json()["summary"]["run_id"]

    r2 = client.post("/api/experiments/run", json={"mode": "mock", "prompt_version": "v2_structured", "max_cost_usd": 0.25})
    assert r2.status_code == 200
    id2 = r2.json()["summary"]["run_id"]

    assert len(client.get("/api/runs?project_id=05-eval-platform").json()["runs"]) == 2
    assert client.get(f"/api/runs/05-eval-platform/{id1}").status_code == 200
    assert client.get(f"/api/compare?project_id=05-eval-platform&baseline={id1}&candidate={id2}").status_code == 200

    gate_ok = client.post(
        "/api/gates/evaluate",
        json={"project_id": "05-eval-platform", "baseline_run_id": id1, "candidate_run_id": id2},
    )
    assert gate_ok.status_code == 200
    assert gate_ok.json()["passed"] is True

    gate_fail = client.post(
        "/api/gates/evaluate",
        json={"project_id": "05-eval-platform", "baseline_run_id": id2, "candidate_run_id": id1},
    )
    assert gate_fail.status_code == 200
    assert gate_fail.json()["passed"] is False

    assert "Eval Platform SPA" in client.get("/").text
    assert client.get("/api/unknown").status_code == 404
