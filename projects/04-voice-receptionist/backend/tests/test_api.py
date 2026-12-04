import importlib.util
from pathlib import Path
from fastapi.testclient import TestClient

from voice_receptionist.api import create_app
from voice_receptionist.config import Settings


def _generate_scenarios(ds_dir: Path) -> None:
    path = Path(__file__).resolve().parents[2] / "dataset" / "generate_scenarios.py"
    spec = importlib.util.spec_from_file_location("generate_scenarios", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    mod.generate_scenarios(ds_dir, seed=42)


def _make_client(tmp_path: Path, with_dist: bool = False) -> TestClient:
    ds_dir = tmp_path / "dataset"
    _generate_scenarios(ds_dir)
    dist_dir = tmp_path / "dist"
    if with_dist:
        dist_dir.mkdir(parents=True, exist_ok=True)
        (dist_dir / "index.html").write_text("<html><body>Voice SPA</body></html>", encoding="utf-8")
    settings = Settings(
        openrouter_api_key="",
        default_model="openai/gpt-4o-mini",
        db_path=tmp_path / "receptionist.db",
        dataset_dir=ds_dir,
        prompts_dir=Path(__file__).resolve().parents[1] / "prompts",
        frontend_dist_dir=dist_dir,
        eval_max_cost_usd=0.25,
    )
    return TestClient(create_app(settings))


def test_health_and_models(tmp_path: Path, monkeypatch) -> None:
    from voice_receptionist import tts as tts_module

    client = _make_client(tmp_path)
    r_h = client.get("/api/health")
    assert r_h.status_code == 200
    assert r_h.json()["status"] == "ok"
    assert len(client.get("/api/models").json()["models"]) >= 3

    r_v = client.get("/api/voices")
    assert r_v.status_code == 200
    assert len(r_v.json()["voices"]) >= 4

    async def _fake_synth(text: str, voice: str = tts_module.DEFAULT_VOICE) -> bytes:
        if voice not in tts_module.VOICE_MAP:
            raise ValueError("Unsupported voice")
        return b"ID3mock-mp3"

    monkeypatch.setattr(tts_module, "synthesize_speech_mp3", _fake_synth)
    r_tts = client.post("/api/tts", json={"text": "Hello", "voice": tts_module.DEFAULT_VOICE})
    assert r_tts.status_code == 200
    assert r_tts.headers["content-type"].startswith("audio/mpeg")
    assert r_tts.content == b"ID3mock-mp3"

    r_bad = client.post("/api/tts", json={"text": "Hello", "voice": "not-a-voice"})
    assert r_bad.status_code == 400


def test_call_turn_appointments_escalations_and_delete(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    r_turn = client.post(
        "/api/calls/turn",
        json={"user_text": "Book a cleaning for Maya Lin 876-555-0199 on 2026-12-07 at 09:00"},
    )
    assert r_turn.status_code == 200
    call_id = r_turn.json()["call_id"]

    r_conf = client.post(
        "/api/calls/turn",
        json={"call_id": call_id, "user_text": "Yes, please confirm."},
    )
    assert r_conf.status_code == 200

    appts = client.get("/api/appointments").json()["appointments"]
    assert len(appts) == 1
    code = appts[0]["confirmation_code"]

    r_esc = client.post(
        "/api/calls/turn",
        json={
            "call_id": call_id,
            "user_text": "I have severe bleeding and swelling, call 876-555-0188",
        },
    )
    assert r_esc.status_code == 200
    assert len(client.get("/api/escalations").json()["escalations"]) == 1

    assert len(client.get("/api/calls").json()["calls"]) == 1
    assert len(client.get(f"/api/calls/{call_id}").json()["turns"]) == 3

    assert client.delete(f"/api/appointments/{code}").status_code == 200
    assert client.delete(f"/api/calls/{call_id}").status_code == 200


def test_evals_and_spa_fallback(tmp_path: Path) -> None:
    client = _make_client(tmp_path, with_dist=True)
    r1 = client.post("/api/evals/runs", json={"mode": "mock", "max_cost_usd": 0.25})
    assert r1.status_code == 200
    id1 = r1.json()["summary"]["run_id"]
    r2 = client.post("/api/evals/runs", json={"mode": "mock", "max_cost_usd": 0.25})
    assert r2.status_code == 200
    id2 = r2.json()["summary"]["run_id"]

    assert len(client.get("/api/evals/runs").json()["runs"]) == 2
    assert client.get(f"/api/evals/runs/{id1}").status_code == 200
    assert client.get(f"/api/evals/compare?baseline={id1}&candidate={id2}").status_code == 200
    assert "Voice SPA" in client.get("/").text
    assert client.get("/api/unknown").status_code == 404
