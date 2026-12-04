import pytest

import proyecto_iii.app as api
from proyecto_ii.ai_api_client import AIClientError
from proyecto_ii.tests.conftest import emt_frame
from proyecto_ii.train import save_model, train_model, transform


@pytest.fixture
def client(emt_frame, tmp_path, monkeypatch):
    """API con un modelo pequeño entrenado con datos sintéticos y proveedor mock."""
    model, profiles, _ = train_model(transform(emt_frame))
    model_path = tmp_path / "model.joblib"
    save_model(model, profiles, model_path)
    monkeypatch.setattr(api, "MODEL_PATH", model_path)
    monkeypatch.setattr(api, "AI_PROVIDER", "mock")
    monkeypatch.setattr(api, "_model", None)
    return api.app.test_client()


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.get_json()
    assert body["status"] == "ok"
    assert body["checks"] == {"model": "ok", "provider": "mock"}


def test_health_sin_modelo(client, tmp_path, monkeypatch):
    monkeypatch.setattr(api, "MODEL_PATH", tmp_path / "missing.joblib")
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json()["status"] == "degraded"


def test_analyze_ok(client):
    response = client.post("/analyze", json={"date": "2026-03-16", "line": "27"})
    assert response.status_code == 200
    body = response.get_json()
    assert body["provider"] == "mock"
    assert body["model"] is None
    assert "summary" in body and body["request_id"]
    assert {p["time_slot"] for p in body["predictions"]} == {"H07", "H08", "H18", "M02"}


def test_analyze_sin_linea(client):
    response = client.post("/analyze", json={"date": "2026-03-16"})
    assert response.status_code == 400
    assert "request_id" in response.get_json()


def test_analyze_fecha_invalida(client):
    response = client.post("/analyze", json={"date": "16/03/2026", "line": "027"})
    assert response.status_code == 400


def test_analyze_linea_desconocida(client):
    response = client.post("/analyze", json={"date": "2026-03-16", "line": "999"})
    assert response.status_code == 404


def test_analyze_fallo_proveedor_ia(client, monkeypatch):
    def fail(*args, **kwargs):
        raise AIClientError("NVIDIA 402: no hay créditos disponibles")
    monkeypatch.setattr(api, "complete", fail)
    response = client.post("/analyze", json={"date": "2026-03-16", "line": "027"})
    assert response.status_code == 503
    body = response.get_json()
    assert body["error"] == "AI provider unavailable"
    assert "402" not in body["error"]
