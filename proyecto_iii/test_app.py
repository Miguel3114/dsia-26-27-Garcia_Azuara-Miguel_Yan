import pytest

import proyecto_iii.app as api
from proyecto_ii.ai_api_client import AIClientError, MockClient
from proyecto_ii.tests.conftest import emt_frame
from proyecto_ii.train import save_model, train_model, transform


@pytest.fixture
def client(emt_frame, tmp_path, monkeypatch):
    """API con un modelo pequeño entrenado con datos sintéticos y proveedor mock."""
    model, profiles, _ = train_model(transform(emt_frame))
    model_path = tmp_path / "model.joblib"
    save_model(model, profiles, model_path)
    monkeypatch.setattr(api, "MODEL_PATH", model_path)
    monkeypatch.setattr(api, "CLIENT", MockClient())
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


def test_metrics(client, tmp_path, monkeypatch):
    metrics_path = tmp_path / "metrics.json"
    metrics_path.write_text('{"model": "RandomForestRegressor", "mae": 54.3, "baseline_mae": 77.6}', encoding="utf-8")
    monkeypatch.setattr(api, "TRAIN_METRICS_PATH", metrics_path)
    monkeypatch.setattr(api, "STATS", {"requests": {}, "errors": 0, "latency_ms_total": 0.0})
    client.get("/health")
    client.post("/analyze", json={"date": "2026-03-16"})
    body = client.get("/metrics").get_json()
    assert body["model"]["mae"] == 54.3 and body["model"]["r2"] is None
    assert body["service"]["requests_by_endpoint"] == {"/health": 1, "/analyze": 1}
    assert (body["service"]["requests_total"], body["service"]["errors"]) == (2, 1)


def test_metrics_sin_entrenamiento(client, tmp_path, monkeypatch):
    monkeypatch.setattr(api, "TRAIN_METRICS_PATH", tmp_path / "missing.json")
    response = client.get("/metrics")
    assert response.status_code == 200
    assert response.get_json()["model"] is None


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
    class FailingClient:
        name, model = "nvidia", "modelo-falso"
        def complete(self, prompt):
            raise AIClientError("NVIDIA 402: no hay créditos disponibles")
    monkeypatch.setattr(api, "CLIENT", FailingClient())
    response = client.post("/analyze", json={"date": "2026-03-16", "line": "027"})
    assert response.status_code == 503
    body = response.get_json()
    assert body["error"] == "AI provider unavailable"
    assert "402" not in body["error"]


def test_predict_ok(client):
    rows = [{"date": "2026-03-16", "line": "27", "time_slot": "H08"},
            {"date": "2026-03-16", "line": "999", "time_slot": "H08"}]
    response = client.post("/predict", json={"rows": rows})
    assert response.status_code == 200
    body = response.get_json()
    assert (body["rows_in"], body["rows_predicted"]) == (2, 1)
    prediction = body["predictions"][0]
    assert (prediction["date"], prediction["line"], prediction["time_slot"]) == ("2026-03-16", "027", "H08")
    assert prediction["predicted_passengers"] > 0
    assert "summary" not in body


def test_predict_sin_rows(client):
    assert client.post("/predict", json={}).status_code == 400
    assert client.post("/predict", json={"rows": []}).status_code == 400


def test_predict_campos_o_formato_invalidos(client):
    assert client.post("/predict", json={"rows": [{"date": "2026-03-16", "line": "27"}]}).status_code == 400
    assert client.post("/predict", json={"rows": [{"date": "16/03/2026", "line": "27", "time_slot": "H08"}]}).status_code == 400
    assert client.post("/predict", json={"rows": [{"date": "2026-03-16", "line": "27", "time_slot": "HXX"}]}).status_code == 400


def test_predict_sin_historial(client):
    response = client.post("/predict", json={"rows": [{"date": "2026-03-16", "line": "999", "time_slot": "H08"}]})
    assert response.status_code == 404
