"""API E2E: predice la demanda EMT de una línea y un día (sklearn) y la explica con IA (mock|hf|nvidia)."""

from __future__ import annotations

import json
import logging
import os
import sys
import time
import uuid
from datetime import date as dt_date, datetime, timezone
from pathlib import Path

import pandas as pd
from flask import Flask, g, jsonify, request

from proyecto_ii.ai_api_client import AIClientError, get_client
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
TRAIN_METRICS_PATH = Path(os.getenv("TRAIN_METRICS_PATH", "proyecto_ii/output/train/metrics.json"))
SLOTS = [f"H{hour:02d}" for hour in range(24)] + [f"M{hour:02d}" for hour in range(8)]

CLIENT = get_client(AI_PROVIDER)

app = Flask(__name__)
_model = None
STARTED_AT = datetime.now(timezone.utc)
STATS = {"requests": {}, "errors": 0, "latency_ms_total": 0.0}


@app.before_request
def start_timer():
    g.start = time.perf_counter()


@app.after_request
def count_request(response):
    endpoint = request.path
    STATS["requests"][endpoint] = STATS["requests"].get(endpoint, 0) + 1
    STATS["errors"] += response.status_code >= 400
    STATS["latency_ms_total"] += (time.perf_counter() - g.start) * 1000
    return response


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
        "provider": CLIENT.name,
    }
    status = "ok" if checks["model"] == "ok" else "degraded"
    return jsonify({"status": status, "checks": checks, "ts": datetime.now(timezone.utc).isoformat()})


@app.get("/metrics")
def metrics():
    """Métricas básicas: calidad del modelo (metrics.json del entrenamiento) y uso del servicio."""
    model_metrics = None
    if TRAIN_METRICS_PATH.exists():
        train = json.loads(TRAIN_METRICS_PATH.read_text(encoding="utf-8"))
        model_metrics = {key: train.get(key) for key in
                         ("model", "mae", "baseline_mae", "improvement_vs_baseline", "r2", "wape",
                          "lines", "train_start", "train_end", "test_start", "test_end")}
    total = sum(STATS["requests"].values())
    return jsonify({
        "model": model_metrics,
        "service": {
            "started_at": STARTED_AT.isoformat(),
            "requests_total": total,
            "requests_by_endpoint": STATS["requests"],
            "errors": STATS["errors"],
            "avg_latency_ms": round(STATS["latency_ms_total"] / total, 1) if total else 0.0,
        },
    })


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
        response = CLIENT.complete(make_prompt(predictions))
    except AIClientError as exc:
        logger.error("analyze_failed request_id=%s provider=%s cause=%r", request_id, CLIENT.name, exc)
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
        "model": CLIENT.model,
    })


@app.post("/predict")
def predict_rows():
    """Predicción pura del modelo sklearn, sin IA: reutiliza predict() y load_model() tal cual."""
    request_id = str(uuid.uuid4())
    payload = request.get_json(silent=True) or {}
    rows = payload.get("rows")
    if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
        return jsonify({"error": "field 'rows' must be a non-empty list of {date, line, time_slot}",
                        "request_id": request_id}), 400
    frame = pd.DataFrame(rows)
    try:
        frame = frame[["date", "line", "time_slot"]].astype(str)
        frame["date"].map(dt_date.fromisoformat)
    except (KeyError, ValueError):
        return jsonify({"error": "each row needs 'date' (YYYY-MM-DD), 'line' and 'time_slot'",
                        "request_id": request_id}), 400

    try:
        model, profiles = get_model()
    except (FileNotFoundError, ValueError) as exc:
        logger.error("predict_failed request_id=%s cause=%r", request_id, exc)
        return jsonify({"error": "model not available", "request_id": request_id}), 503
    try:
        predictions = predict(frame, model, profiles)
    except ValueError:
        return jsonify({"error": "invalid 'time_slot' (expected H00-H23 or M00-M07)", "request_id": request_id}), 400
    if predictions.empty:
        return jsonify({"error": "none of the rows has history in the model", "request_id": request_id}), 404

    predictions["date"] = predictions["date"].dt.strftime("%Y-%m-%d")
    logger.info("predict_ok request_id=%s rows_in=%d rows_predicted=%d", request_id, len(frame), len(predictions))
    return jsonify({
        "request_id": request_id,
        "rows_in": len(frame),
        "rows_predicted": len(predictions),
        "predictions": predictions[["date", "line", "time_slot", "predicted_passengers",
                                    "baseline_passengers"]].to_dict("records"),
    })


if __name__ == "__main__":
    app.run(debug=True, port=8000)
