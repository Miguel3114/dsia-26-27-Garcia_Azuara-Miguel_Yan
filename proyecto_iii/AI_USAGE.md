# AI_USAGE — Proyecto III

## 1. IA dentro de la aplicación

La API reutiliza el cliente de IA del Proyecto II (`proyecto_ii/ai_api_client.py`, documentado en su [AI_USAGE](../proyecto_ii/AI_USAGE.md)): un contrato `AIClient` (Protocol) con una clase por proveedor. El proveedor se elige con la variable `AI_PROVIDER` y la API recibe el cliente ya creado:

| Proveedor | Uso | Modelo |
| --- | --- | --- |
| `mock` | Por defecto, tests y CI (sin red ni clave) | — |
| `nvidia` | Proveedor real de la demo (`NVIDIA_API_KEY` en `.env` o como secreto en Render) | `nvidia/nemotron-3.5-super-vl-120b-a12b` |
| `hf` | Implementado; sin créditos en la cuenta (`402` con todos los modelos probados) | `openai/gpt-oss-20b` (configurable con `HF_MODEL`) |

- **Tarea:** `chat_completion`, para explicar en español la predicción del modelo sklearn.
- **Datos enviados:** solo agregados (periodo, número de predicciones, total de viajeros, franja y línea con más demanda); nunca el CSV ni registros individuales.
- **Fallos:** si el proveedor falla, la API responde `503` sin mostrar el detalle al cliente; la causa queda en el log.

## 2. Asistentes de IA usados durante el desarrollo

**Herramienta:** Claude Code · **modelo:** Claude Opus 5.5 (`claude-opus-5-5`).

### 2026-11-25 — Refactor de `predict()` (Proyecto II) para entradas sin historial

- **Objetivo:** `predict()` lanzaba un `ValueError` de scikit-learn ("Found array with 0 sample(s)") cuando ninguna línea/franja de la entrada tenía historial. La comprobación `if predictions.empty` de `predict.py` era código muerto y la API tenía que capturar cualquier `ValueError` para devolver `404`.
- **Prompts (cadena del catálogo):**
  1. Explicar: "¿Cuál es el error de `predict()`?" → causa: `add_profiles()` descarta las filas sin historial y el modelo recibe 0 filas.
  2. Plan: `predict()` devuelve la tabla vacía sin llamar al modelo; (2) la API usa `predictions.empty` → `404`.
  3. Un paso: "Implementa SOLO el paso 1. Diff mínimo. Sin dependencias nuevas."
  4. Tests: caso límite (línea desconocida → tabla vacía) + red de seguridad del CLI.
- **Red de seguridad:** 45 tests del Proyecto II en verde antes del cambio; test nuevo del CLI (exit 2 con solo líneas desconocidas) en verde antes y después; test del caso límite en rojo antes del cambio.
- **Aceptado:** `if data.empty: ... return result` en `predict()` (3 líneas); en la API, `if predictions.empty` → `404` en lugar de `try/except ValueError`.
- **Rechazado:**
  - Rellenar en `add_profiles()` las filas sin historial con una media global: cambiaba el comportamiento observable (las 285 filas de septiembre sin historial pasarían a predecirse y cambiarían las métricas).
- **Verificación:** `pytest -q` → 102 passed (2 tests nuevos) · diff: 3 líneas en `proyecto_ii/predict.py`, 2 en `proyecto_iii/app.py`, 21 de tests · prueba con el modelo real: línea 27 → `200`, línea 999 → `404`.

### 2026-12-04 — Cambios pedidos en la corrección del Proyecto II

- **Herramienta:** Claude Code · **modelo:** Claude Opus 5.5 (`claude-opus-5-5`)
- **Objetivo:** aplicar los comentarios del profesor: cliente de IA como clase/Protocol inyectable, `logging` en lugar de `print`, festivos fuera del código, intento de una llamada real a Hugging Face y un endpoint `/predict`.
- **Aceptado:**
  - `AIClient` (Protocol) con `MockClient`, `HFClient` y `NvidiaClient`, un diccionario `CLIENTS` y `get_client()`. La API crea el cliente al arrancar y los tests le inyectan un `MockClient` o un cliente que falla. Se mantiene `complete(provider, prompt, model)` como atajo para la CLI del Proyecto II.
  - `logging` con el formato de `pipeline_emt.py` en `ingest.py` y `check_metrics.py`, con los mismos códigos de salida.
  - Festivos en `proyecto_ii/config/festivos_madrid.json`, leídos por `load_holidays()`. Se comprobó que se cargan las mismas 42 fechas que antes.
  - `POST /predict`, que reutiliza `predict()` y `load_model()` sin cambios.
- **Intento de llamada real a Hugging Face (04/12/2026):** con `HFClient` y `provider="auto"` se probaron los 8 modelos de texto más descargados que tienen proveedor activo (`deepseek-ai/DeepSeek-V3.2`, `Qwen/Qwen3-14B`, `Qwen/Qwen3-32B`, `Qwen/Qwen3-30B-A3B`, `Qwen/Qwen3-Coder-30B-A3B-Instruct`, `openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `meta-llama/Llama-3.1-8B-Instruct`). Todos responden `402 Payment Required`. Otros modelos más pequeños (Qwen2.5-7B, Mistral-7B, Gemma-2-2B, SmolLM3-3B) dan `400` porque ya no los sirve ningún proveedor, o `410` en `hf-inference`. Todos los proveedores de HF cobran de los mismos créditos mensuales de la cuenta, así que el bloqueo es la cuenta y no el modelo: la llamada real se cierra con NVIDIA, que es compatible con OpenAI y tiene créditos gratuitos. El código de HF queda listo; para usarlo basta con `AI_PROVIDER=hf` y un token con créditos.
- **Rechazado:** usar la librería `holidays` para los festivos: incluye los de la Comunidad de Madrid, pero no los dos locales (San Isidro y la Almudena) que usa el modelo.
- **Verificación:** `pytest -q` → 108 passed (6 tests nuevos) · con el modelo real, `/analyze` de la línea 27 el 15/09/2026 sigue dando 25.922 viajeros y `/predict` en H08 da 2.632,8, igual que antes.

### 2026-12-05 — Monitorización (`/metrics`) y uso de `/predict` en el dashboard

- **Herramienta:** Claude Code · **modelo:** Claude Opus 5.5 (`claude-opus-5-5`)
- **Objetivo:** completar la parte de operación del dashboard con métricas básicas, como propone el enunciado ("métricas básicas, logs recientes o estado del pipeline/modelo"), y que el dashboard use también `/predict`.
- **Aceptado:**
  - `GET /metrics`, que devuelve:
    - la calidad del modelo, leída del `metrics.json` que ya genera `train.py`;
    - contadores de uso del servicio en memoria: peticiones por endpoint, errores y latencia media, con `before_request` y `after_request` de Flask.
  - Lateral del dashboard con MAE, mejora frente al baseline, R², periodo de entrenamiento, peticiones, errores y latencia.
  - Pestaña *Predicción por franjas*, que llama a `/predict` para varias líneas y franjas.
  - Las funciones de cada pestaña terminan con `return` en lugar de `st.stop()`, para que un error en una pestaña no impida dibujar la otra.
- **Rechazado:**
  - `prometheus_client`: añadía una dependencia y un formato que el dashboard no necesita.
  - Guardar los contadores en disco o en una base de datos: con 1 worker de gunicorn basta la memoria. Se documenta que se reinician al reiniciar el servicio.
- **Verificación:** `pytest -q` → 111 passed (3 tests nuevos) · con el modelo real y la API local:
  - el lateral muestra MAE 54,3 y R² 0,928;
  - *Predicción por franjas* con las líneas 27 y 34 devuelve 12 de 12 combinaciones (línea 27, H08: 2.632,8);
  - `/analyze` sigue dando 25.922 viajeros.