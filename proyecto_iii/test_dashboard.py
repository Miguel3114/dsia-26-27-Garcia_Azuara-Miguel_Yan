from pathlib import Path
from types import SimpleNamespace

import requests
from streamlit.testing.v1 import AppTest

DASHBOARD = str(Path(__file__).parent / "dashboard.py")
HEALTH = {"status": "ok", "checks": {"model": "ok", "provider": "mock"}}
METRICS = {
    "model": {"model": "RandomForestRegressor", "mae": 54.3, "baseline_mae": 77.6, "improvement_vs_baseline": 0.301,
              "r2": 0.928, "wape": 0.157, "lines": 245, "train_start": "2024-01-01", "train_end": "2026-02-17",
              "test_start": "2026-02-18", "test_end": "2026-08-31"},
    "service": {"started_at": "2026-12-05T10:00:00+00:00", "requests_total": 7, "requests_by_endpoint": {},
                "errors": 1, "avg_latency_ms": 12.3},
}
ANALYZE = {
    "request_id": "abc", "date": "2026-09-15", "line": "27", "provider": "mock", "model": None,
    "total_predicted_passengers": 1234.0, "summary": "[mock] Resumen generado sin IA externa",
    "predictions": [{"time_slot": "H07", "predicted_passengers": 100.0, "baseline_passengers": 90.0}],
}
PREDICT = {
    "request_id": "def", "rows_in": 12, "rows_predicted": 1,
    "predictions": [{"date": "2026-09-15", "line": "027", "time_slot": "H07",
                     "predicted_passengers": 100.0, "baseline_passengers": 90.0}],
}


def fake_api(monkeypatch, post_status=200, post_body=None):
    """Sustituye las llamadas HTTP del dashboard por respuestas fijas de la API."""
    monkeypatch.delenv("API_URL", raising=False)
    calls = []
    def get(url, timeout):
        calls.append(url)
        return SimpleNamespace(json=lambda: METRICS if url.endswith("/metrics") else HEALTH)
    def post(url, json, timeout):
        calls.append((url, json))
        body = post_body or (PREDICT if url.endswith("/predict") else ANALYZE)
        return SimpleNamespace(status_code=post_status, json=lambda: body)
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(requests, "post", post)
    return calls


def test_dashboard_muestra_health_y_metricas(monkeypatch):
    calls = fake_api(monkeypatch)
    at = AppTest.from_file(DASHBOARD).run()
    assert not at.exception
    assert at.sidebar.metric[0].value == "ok"
    assert at.sidebar.metric[1].value == "54,3"
    assert calls == ["http://127.0.0.1:8000/health", "http://127.0.0.1:8000/metrics"]


def test_dashboard_llama_a_analyze(monkeypatch):
    calls = fake_api(monkeypatch)
    at = AppTest.from_file(DASHBOARD).run()
    at.button[0].click().run()
    assert not at.exception
    assert calls[-1] == ("http://127.0.0.1:8000/analyze", {"date": "2026-09-15", "line": "27"})
    assert any("[mock] Resumen" in md.value for md in at.markdown)


def test_dashboard_llama_a_predict(monkeypatch):
    calls = fake_api(monkeypatch)
    at = AppTest.from_file(DASHBOARD).run()
    at.button[1].click().run()
    assert not at.exception
    url, payload = calls[-1]
    assert url == "http://127.0.0.1:8000/predict"
    assert len(payload["rows"]) == 12
    assert payload["rows"][0] == {"date": "2026-09-15", "line": "27", "time_slot": "H07"}
    assert at.dataframe[0].value["Línea"].tolist() == ["027"]


def test_dashboard_muestra_error_de_la_api(monkeypatch):
    fake_api(monkeypatch, 404, {"error": "line '999' not found in the model", "request_id": "xyz"})
    at = AppTest.from_file(DASHBOARD).run()
    at.button[0].click().run()
    assert "not found" in at.error[0].value
