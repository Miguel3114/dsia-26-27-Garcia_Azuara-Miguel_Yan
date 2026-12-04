"""Dashboard Streamlit: consume la API (/health y /analyze), no carga el modelo directamente."""

import os
from datetime import date

import pandas as pd
import requests
import streamlit as st

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000").rstrip("/")


def fmt(value: float) -> str:
    """Número con punto de miles, como en español (25.922)."""
    return f"{value:,.0f}".replace(",", ".")


st.set_page_config(page_title="Demanda EMT Madrid", page_icon="🚌", layout="wide")
st.title("🚌 Demanda de viajeros EMT Madrid")
st.caption("Predicción por línea y franja horaria con scikit-learn, explicada con IA generativa")

# Operación: estado del backend
with st.sidebar:
    st.header("Estado de la API")
    st.caption(API_URL)
    try:
        health = requests.get(f"{API_URL}/health", timeout=90).json()
        st.metric("Estado", health["status"])
        checks = health["checks"]
        st.markdown(f"**Modelo:** {'✅ cargado' if checks['model'] == 'ok' else '⚠️ ' + checks['model']}")
        st.markdown(f"**Proveedor de IA:** `{checks['provider']}`")
    except requests.RequestException:
        st.error("API no disponible")

# Producto: predicción + explicación con IA
col_date, col_line, col_button = st.columns([2, 2, 1], vertical_alignment="bottom")
day = col_date.date_input("Fecha", value=date(2026, 9, 15), format="DD/MM/YYYY")
line = col_line.text_input("Línea", value="27")
run = col_button.button("Predecir y explicar", type="primary", width="stretch")

if run:
    with st.spinner("Calculando la predicción y pidiendo la explicación a la IA..."):
        try:
            response = requests.post(f"{API_URL}/analyze", json={"date": day.isoformat(), "line": line}, timeout=90)
        except requests.RequestException:
            st.error("No se pudo conectar con la API")
            st.stop()
    body = response.json()
    if response.status_code != 200:
        st.error(f"{body.get('error')} (request_id: {body.get('request_id')})")
        st.stop()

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
