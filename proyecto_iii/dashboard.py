"""Dashboard Streamlit: consume la API (/health, /metrics, /analyze y /predict), no carga el modelo directamente."""

import os
from datetime import date

import pandas as pd
import requests
import streamlit as st

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000").rstrip("/")
SLOTS = [f"H{hour:02d}" for hour in range(24)] + [f"M{hour:02d}" for hour in range(8)]


def fmt(value: float) -> str:
    """Número con punto de miles, como en español (25.922)."""
    return f"{value:,.0f}".replace(",", ".")


def call_api(path: str, payload: dict):
    """POST a la API; devuelve el cuerpo si es 200 o muestra el error (con su request_id) y devuelve None."""
    try:
        response = requests.post(f"{API_URL}{path}", json=payload, timeout=90)
    except requests.RequestException:
        st.error("No se pudo conectar con la API")
        return None
    body = response.json()
    if response.status_code != 200:
        st.error(f"{body.get('error')} (request_id: {body.get('request_id')})")
        return None
    return body


def show_analysis(day: date, line: str) -> None:
    """Producto: predicción de todas las franjas del día + explicación de la IA (/analyze)."""
    with st.spinner("Calculando la predicción y pidiendo la explicación a la IA..."):
        body = call_api("/analyze", {"date": day.isoformat(), "line": line})
    if body is None:
        return

    predictions = pd.DataFrame(body["predictions"])
    peak = predictions.loc[predictions["predicted_passengers"].idxmax()]
    baseline_total = predictions["baseline_passengers"].sum()
    change = (body["total_predicted_passengers"] / baseline_total - 1) * 100 if baseline_total else 0.0

    st.divider()
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Viajeros previstos en el día", fmt(body["total_predicted_passengers"]))
    m2.metric("Franja con más demanda", peak["time_slot"], f"{fmt(peak['predicted_passengers'])} viajeros", delta_color="off")
    m3.metric("Frente a la media histórica", f"{change:+.1f} %".replace(".", ","))
    m4.metric("Franjas con predicción", len(predictions))

    st.subheader(f"Línea {body['line']} · {day.strftime('%d/%m/%Y')}")
    chart = predictions.set_index("time_slot").rename(columns={
        "predicted_passengers": "Predicción", "baseline_passengers": "Media histórica"})
    st.bar_chart(chart[["Predicción", "Media histórica"]], stack=False, color=["#FCA311", "#8D99AE"],
                 x_label="Franja horaria", y_label="Viajeros")

    with st.container(border=True):
        st.markdown(f"#### 🤖 Explicación de la IA · `{body['provider']}`")
        st.write(body["summary"])
        st.caption(f"request_id: {body['request_id']} · modelo IA: {body['model'] or '—'}")

    with st.expander("Ver la tabla de predicciones"):
        st.dataframe(chart, width="stretch")


def show_slot_predictions(day: date, lines: str, slots: list[str]) -> None:
    """Producto: predicción pura del modelo sklearn (/predict) para varias líneas y franjas, sin IA."""
    rows = [{"date": day.isoformat(), "line": line.strip(), "time_slot": slot}
            for line in lines.split(",") if line.strip() for slot in slots]
    if not rows:
        st.warning("Indica al menos una línea y una franja")
        return
    body = call_api("/predict", {"rows": rows})
    if body is None:
        return

    st.caption(f"{body['rows_predicted']} de {body['rows_in']} combinaciones con historial · "
               f"request_id: {body['request_id']}")
    table = pd.DataFrame(body["predictions"]).rename(columns={
        "line": "Línea", "time_slot": "Franja", "predicted_passengers": "Predicción",
        "baseline_passengers": "Media histórica"})
    st.bar_chart(table, x="Franja", y="Predicción", color="Línea", stack=False,
                 x_label="Franja horaria", y_label="Viajeros")
    st.dataframe(table[["Línea", "Franja", "Predicción", "Media histórica"]], width="stretch", hide_index=True)


st.set_page_config(page_title="Demanda EMT Madrid", page_icon="🚌", layout="wide")
st.title("🚌 Demanda de viajeros EMT Madrid")
st.caption("Predicción por línea y franja horaria con scikit-learn, explicada con IA generativa")

with st.sidebar:
    st.header("Estado de la API")
    st.caption(API_URL)
    try:
        health = requests.get(f"{API_URL}/health", timeout=90).json()
        st.metric("Estado", health["status"])
        checks = health["checks"]
        st.markdown(f"**Modelo:** {'✅ cargado' if checks['model'] == 'ok' else '⚠️ ' + checks['model']}")
        st.markdown(f"**Proveedor de IA:** `{checks['provider']}`")

        metrics = requests.get(f"{API_URL}/metrics", timeout=90).json()
        model = metrics["model"]
        if model:
            st.header("Modelo")
            st.metric("MAE (viajeros)", f"{model['mae']:.1f}".replace(".", ","),
                      f"{-model['improvement_vs_baseline'] * 100:.1f} % vs baseline".replace(".", ","),
                      delta_color="inverse")
            st.metric("R²", f"{model['r2']:.3f}".replace(".", ","))
            st.caption(f"Entrenado del {model['train_start']} al {model['train_end']} · {model['lines']} líneas")
        service = metrics["service"]
        st.header("Servicio")
        s1, s2 = st.columns(2)
        s1.metric("Peticiones", service["requests_total"])
        s2.metric("Errores", service["errors"])
        st.metric("Latencia media", f"{service['avg_latency_ms']:.0f} ms")
        st.caption(f"Desde {service['started_at'][:19].replace('T', ' ')} UTC")
    except (requests.RequestException, ValueError, KeyError):
        st.error("API no disponible")

tab_ai, tab_slots = st.tabs(["🤖 Análisis del día con IA", "📊 Predicción por franjas"])

with tab_ai:
    col_date, col_line, col_button = st.columns([2, 2, 1], vertical_alignment="bottom")
    day = col_date.date_input("Fecha", value=date(2026, 9, 15), format="DD/MM/YYYY")
    line = col_line.text_input("Línea", value="27")
    if col_button.button("Predecir y explicar", type="primary", width="stretch"):
        show_analysis(day, line)

with tab_slots:
    st.caption("Predicción directa del modelo sklearn (`/predict`), sin IA, para comparar líneas y franjas.")
    col_date, col_lines = st.columns(2)
    slots_day = col_date.date_input("Fecha", value=date(2026, 9, 15), format="DD/MM/YYYY", key="slots_day")
    slots_lines = col_lines.text_input("Líneas (separadas por comas)", value="27, 34", key="slots_lines")
    slots = st.multiselect("Franjas", SLOTS, default=["H07", "H08", "H09", "H17", "H18", "H19"])
    if st.button("Predecir franjas", width="stretch"):
        show_slot_predictions(slots_day, slots_lines, slots)
