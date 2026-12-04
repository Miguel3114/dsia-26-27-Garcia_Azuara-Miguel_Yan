"""API E2E: predice la demanda EMT de una línea y un día (sklearn) y la explica con IA (mock|hf|nvidia)."""

from __future__ import annotations

import logging
import os
import sys
import time
import uuid
from datetime import date as dt_date, datetime, timezone
from pathlib import Path

import pandas as pd
from flask import Flask, jsonify, request

from proyecto_ii.ai_api_client import DEFAULT_HF_MODEL, DEFAULT_NVIDIA_MODEL, AIClientError, complete
from proyecto_ii.predict import make_prompt, predict
from proyecto_ii.train import load_model

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("dsia.api")

AI_PROVIDER = os.getenv("AI_PROVIDER") or "mock"
MODEL_PATH = Path(os.getenv("MODEL_PATH", "proyecto_ii/models/demand_model.joblib"))
SLOTS = [f"H{hour:02d}" for hour in range(24)] + [f"M{hour:02d}" for hour in range(8)]

if AI_PROVIDER == "hf" and not os.getenv("HF_TOKEN"):
    raise RuntimeError("AI_PROVIDER=hf requiere HF_TOKEN")
if AI_PROVIDER == "nvidia" and not os.getenv("NVIDIA_API_KEY"):
    raise RuntimeError("AI_PROVIDER=nvidia requiere NVIDIA_API_KEY")

app = Flask(__name__)
_model = None


def get_model():
    """Carga el modelo del Proyecto II una sola vez (la primera petición que lo necesita)."""
    global _model
    if _model is None:
        _model = load_model(MODEL_PATH)
    return _model


@app.get("/health")
def health():
    checks = {
        "model": "ok" if MODEL_PATH.exists() else f"missing: {MODEL_PATH.name}",
        "provider": AI_PROVIDER,
    }
    status = "ok" if checks["model"] == "ok" else "degraded"
    return jsonify({"status": status, "checks": checks, "ts": datetime.now(timezone.utc).isoformat()})


@app.post("/analyze")
def analyze():
    request_id = str(uuid.uuid4())
    payload = request.get_json(silent=True) or {}
    date, line = payload.get("date"), payload.get("line")
    if not isinstance(date, str) or not isinstance(line, str) or not line.strip():
        return jsonify({"error": "fields 'date' (YYYY-MM-DD) and 'line' are required", "request_id": request_id}), 400
    try:
        date = dt_date.fromisoformat(date).isoformat()
    except ValueError:
        return jsonify({"error": "field 'date' must be YYYY-MM-DD", "request_id": request_id}), 400

    try:
        model, profiles = get_model()
    except (FileNotFoundError, ValueError) as exc:
        logger.error("analyze_failed request_id=%s cause=%r", request_id, exc)
        return jsonify({"error": "model not available", "request_id": request_id}), 503
    predictions = predict(pd.DataFrame({"date": date, "line": line, "time_slot": SLOTS}), model, profiles)
    if predictions.empty:
        return jsonify({"error": f"line '{line}' not found in the model", "request_id": request_id}), 404

    start = time.perf_counter()
    try:
        response = complete(AI_PROVIDER, make_prompt(predictions))
    except AIClientError as exc:
        logger.error("analyze_failed request_id=%s provider=%s cause=%r", request_id, AI_PROVIDER, exc)
        return jsonify({"error": "AI provider unavailable", "request_id": request_id}), 503
    latency_ms = (time.perf_counter() - start) * 1000

    logger.info("analyze_ok request_id=%s date=%s line=%s provider=%s latency_ms=%.1f",
                request_id, date, line, response.provider, latency_ms)
    return jsonify({
        "request_id": request_id,
        "date": date,
        "line": line,
        "predictions": predictions[["time_slot", "predicted_passengers", "baseline_passengers"]].to_dict("records"),
        "total_predicted_passengers": round(float(predictions["predicted_passengers"].sum()), 1),
        "summary": response.text,
        "provider": response.provider,
        "model": {"hf": os.getenv("HF_MODEL", DEFAULT_HF_MODEL),
        "nvidia": os.getenv("NVIDIA_MODEL", DEFAULT_NVIDIA_MODEL)}.get(response.provider),
    })


if __name__ == "__main__":
    app.run(debug=True, port=8000)
