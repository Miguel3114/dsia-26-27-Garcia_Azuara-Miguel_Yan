from pathlib import Path
from types import SimpleNamespace

import requests
from streamlit.testing.v1 import AppTest

DASHBOARD = str(Path(__file__).parent / "dashboard.py")
ANALYZE = {
    "request_id": "abc", "date": "2026-09-15", "line": "27", "provider": "mock", "model": None,
    "total_predicted_passengers": 1234.0, "summary": "[mock] Resumen generado sin IA externa",
    "predictions": [{"time_slot": "H07", "predicted_passengers": 100.0, "baseline_passengers": 90.0}],
}


def fake_api(monkeypatch, analyze_status=200, analyze_body=ANALYZE):
    """Sustituye las llamadas HTTP del dashboard por respuestas fijas de la API."""
    monkeypatch.delenv("API_URL", raising=False)
    calls = []
    def get(url, timeout):
        calls.append(url)
        return SimpleNamespace(json=lambda: {"status": "ok", "checks": {"model": "ok", "provider": "mock"}})
    def post(url, json, timeout):
        calls.append((url, json))
        return SimpleNamespace(status_code=analyze_status, json=lambda: analyze_body)
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(requests, "post", post)
    return calls


def test_dashboard_muestra_health(monkeypatch):
    calls = fake_api(monkeypatch)
    at = AppTest.from_file(DASHBOARD).run()
    assert not at.exception
    assert at.sidebar.metric[0].value == "ok"
    assert calls == ["http://127.0.0.1:8000/health"]


def test_dashboard_llama_a_analyze(monkeypatch):
    calls = fake_api(monkeypatch)
    at = AppTest.from_file(DASHBOARD).run()
    at.button[0].click().run()
    assert not at.exception
    assert calls[-1] == ("http://127.0.0.1:8000/analyze", {"date": "2026-09-15", "line": "27"})
    assert any("[mock] Resumen" in md.value for md in at.markdown)


def test_dashboard_muestra_error_de_la_api(monkeypatch):
    fake_api(monkeypatch, 404, {"error": "line '999' not found in the model", "request_id": "xyz"})
    at = AppTest.from_file(DASHBOARD).run()
    at.button[0].click().run()
    assert "not found" in at.error[0].value
