# Proyecto III — Predicción de demanda EMT Madrid: API, dashboard y despliegue

## Objetivo

Completar el ciclo End-to-End del Trabajo Final sobre los datos de demanda de viajeros de la EMT de Madrid:

```text
Ingesta → Procesamiento → Modelo sklearn + IA generativa → API Flask → Dashboard Streamlit → Despliegue (Render)
```

El Proyecto III **amplía el Proyecto II**: la API importa la ingesta, el preprocesado, el modelo y el cliente de IA de `proyecto_ii`, que a su vez reutiliza la carga y validación de `proyecto_i/emt_app`. Mismo repositorio, mismo dominio y mismos datos.

## Arquitectura

| Capa | Archivo | Proyecto |
| --- | --- | --- |
| Carga y validación de datos EMT | `proyecto_i/emt_app/loader.py`, `validator.py` | I |
| Ingesta, pipeline con logs y control de calidad | `proyecto_ii/ingest.py`, `pipeline_emt.py`, `check_metrics.py` | II |
| Entrenamiento e inferencia (RandomForest + `joblib`) | `proyecto_ii/train.py`, `predict.py` | II |
| Cliente de IA: contrato `AIClient` (Protocol) con una clase por proveedor (`MockClient`, `HFClient`, `NvidiaClient`) | `proyecto_ii/ai_api_client.py` | II–III |
| Festivos de Madrid (configuración) | `proyecto_ii/config/festivos_madrid.json` | III |
| **API** (`/health`, `/metrics`, `/predict`, `/analyze`) | `proyecto_iii/app.py` | III |
| **Dashboard** web | `proyecto_iii/dashboard.py` | III |
| Tests de la API y del dashboard | `proyecto_iii/test_app.py`, `test_dashboard.py` | III |
| Build y smoke test | `proyecto_iii/scripts/build.sh`, `smoke_test.sh` | III |
| Despliegue (Blueprint de Render) | `render.yaml` (raíz) | III |

El dashboard **no carga el modelo**: todo pasa por la API.

## Instalación

Desde la **raíz del repositorio**, con Python 3.12 (`.python-version`):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r proyecto_iii/requirements.txt
```

| Variable | Uso | Por defecto |
| --- | --- | --- |
| `AI_PROVIDER` | Proveedor de IA de la API: `mock`, `hf` o `nvidia` | `mock` |
| `NVIDIA_API_KEY` / `HF_TOKEN` | Clave del proveedor real (solo si `AI_PROVIDER` lo usa; nunca en Git) | — |
| `MODEL_PATH` | Ruta del modelo entrenado | `proyecto_ii/models/demand_model.joblib` |
| `LOG_LEVEL` | Nivel de log | `INFO` |
| `API_URL` | URL de la API que consume el dashboard | `http://127.0.0.1:8000` |

La API crea el cliente de IA al arrancar con `get_client(AI_PROVIDER)` y lo usa a través del contrato `AIClient`, sin `if`/`elif` por proveedor. Si `AI_PROVIDER` es `hf` o `nvidia` y falta su clave, la API falla al arrancar con un mensaje claro.

## 1. Entrenar e inferir

El modelo `.joblib` no se versiona: se genera con el pipeline del Proyecto II. Opción rápida (descarga el CSV de 2026 del portal de la EMT, limpia, comprueba la calidad y entrena), en Git Bash:

```bash
bash proyecto_iii/scripts/build.sh
```

Es el mismo build que ejecuta Render. Los resultados publicados en el [README del Proyecto II](../proyecto_ii/README.md) usan el histórico 2024–2026. El paso a paso de ingesta, limpieza, entrenamiento e inferencia por lotes (`python -m proyecto_ii.predict`) está en ese README.

Con la API, la inferencia se hace bajo demanda: `/analyze` predice todas las franjas de una línea y un día con el modelo guardado.

## 2. Arrancar la API

```powershell
python -m proyecto_iii.app
```

Escucha en `http://127.0.0.1:8000`. Endpoints:

| Endpoint | Qué hace | Respuestas |
| --- | --- | --- |
| `GET /health` | Estado del servicio: `checks.model` (existe el `.joblib`) y `checks.provider` | `200` con `status: ok`, o `degraded` si falta el modelo |
| `GET /metrics` | Métricas básicas: calidad del modelo, leída del `metrics.json` del entrenamiento (MAE, MAE del baseline, mejora, R², WAPE y periodo), y uso del servicio (peticiones por endpoint, errores y latencia media desde el arranque, en memoria) | `200`; `model` es `null` si no hay `metrics.json` |
| `POST /predict` | Predicción pura del modelo sklearn, sin IA. Recibe `{"rows": [{"date": "AAAA-MM-DD", "line": "27", "time_slot": "H08"}, …]}` y reutiliza `predict()` y `load_model()` tal cual | `200` con la predicción y el baseline de cada fila con historial; `400` si faltan campos o el formato no es válido; `404` si ninguna fila tiene historial; `503` si el modelo no está disponible |
| `POST /analyze` | Recibe `{"date": "AAAA-MM-DD", "line": "27"}`, predice los viajeros de cada franja y pide a la IA una explicación | `200`; `400` si faltan campos o la fecha no es válida; `404` si la línea no está en el modelo; `503` si el modelo o la IA no están disponibles |

Ejemplos (en PowerShell, `curl.exe`):

```powershell
curl.exe http://127.0.0.1:8000/health
curl.exe http://127.0.0.1:8000/metrics
curl.exe -X POST http://127.0.0.1:8000/predict -H "Content-Type: application/json" -d '{\"rows\":[{\"date\":\"2026-09-15\",\"line\":\"27\",\"time_slot\":\"H08\"}]}'
curl.exe -X POST http://127.0.0.1:8000/analyze -H "Content-Type: application/json" -d '{\"date\":\"2026-09-15\",\"line\":\"27\"}'
```

La respuesta de `/analyze` incluye `request_id`, `predictions` (franja, predicción y baseline), `total_predicted_passengers`, `summary`, `provider` y `model` (`null` en mock). Cada petición se registra en el log (stdout) con su `request_id` y `latency_ms`; los errores nunca devuelven trazas al cliente.

## 3. Arrancar el dashboard

Con la API en marcha, en otra terminal:

```powershell
streamlit run proyecto_iii/dashboard.py
```

Se abre en `http://localhost:8501`:

- **Operación (lateral):**
  - estado de la API según `/health`;
  - calidad del modelo según `/metrics`: MAE, mejora frente al baseline, R² y periodo de entrenamiento;
  - uso del servicio: peticiones, errores y latencia media.
- **Producto, pestaña *Análisis del día con IA*:** se elige fecha y línea, y el botón *Predecir y explicar* llama a `/analyze`. Muestra el total de viajeros del día, una gráfica de barras con la predicción y el baseline por franja, la explicación de la IA y el `request_id`.
- **Producto, pestaña *Predicción por franjas*:** se eligen una fecha, varias líneas separadas por comas y varias franjas, y el botón *Predecir franjas* llama a `/predict`. Muestra una gráfica que compara las líneas por franja y una tabla con la predicción y la media histórica. No usa la IA.
- Los errores de la API (400, 404, 503) se muestran con su `request_id`.

### Evidencia de que el dashboard consume el backend real

El `request_id` que muestra el dashboard bajo la explicación es el mismo que aparece en el log de la API en la línea `analyze_ok`. Ejemplo de una ejecución local (línea 27, 15/09/2026, 25.922 viajeros estimados):

```text
2026-11-23 20:41:44 INFO dsia.api analyze_ok request_id=90f536d1-c944-4022-851d-ec5c461d8c1a date=2026-09-15 line=27 provider=mock latency_ms=1.6
```

Además, `test_dashboard.py` comprueba que el lateral consulta `/health` y `/metrics`, que *Predecir y explicar* llama a `/analyze` con la fecha y la línea elegidas, y que *Predecir franjas* llama a `/predict` con una fila por cada línea y franja.

## 4. Tests e integración continua

```powershell
python -m pytest -q -c pytest.ini proyecto_iii
python -m pytest -q -c pytest.ini
```

- **17 tests del Proyecto III**, sin red y con un `MockClient` inyectado:
  - `/health`, con y sin modelo;
  - `/metrics`, con y sin `metrics.json`, incluido el recuento de peticiones y errores;
  - `/analyze`: correcto, campos que faltan, fecha inválida, línea desconocida y fallo del proveedor de IA (503);
  - `/predict`: correcto, sin filas, campos o formato no válidos y sin historial;
  - cuatro tests del dashboard con la API simulada.
- **111 tests en todo el repositorio** (Proyectos I, II y III).
- El workflow `.github/workflows/ci.yml` ejecuta en GitHub Actions un job por proyecto, incluido `test_proyecto_iii`, con Python 3.12.

## 5. Despliegue

Despliegue en **Render** con el Blueprint `render.yaml` (dos servicios web, plan gratuito).

**URL de la API:** https://dsia-emt-api.onrender.com · **URL del dashboard:** https://dsia-emt-dashboard.onrender.com

En el plan gratuito, el servicio se duerme cuando no se usa y la primera petición puede tardar unos 50 segundos.

**Evidencia del despliegue:**

- **04/12/2026, primer despliegue con `mock`:** smoke test `OK`. La predicción hecha desde el dashboard publicado aparece en el log de la API en Render con el mismo `request_id` que muestra la pantalla:

  ```text
  2026-12-04 18:42:14,355 INFO dsia.api analyze_ok request_id=6bb52493-ffc6-4a69-a923-bf5bdd333ad6 date=2026-09-15 line=27 provider=mock latency_ms=2.1
  ```

- **07/12/2026, despliegue con IA real:**
  - el smoke test de los cuatro endpoints da `OK` contra la URL pública;
  - `/health` devuelve `"provider": "nvidia"`;
  - `POST /analyze` (línea 27, 15/09/2026) responde con `request_id=9b33bcfb-ebfa-4473-a493-89e3ab7486db`, `provider=nvidia`, `model=nvidia/nemotron-3.5-super-vl-120b-a12b`, 21.499 viajeros previstos y una explicación en español generada por Nemotron.

**Métricas del modelo desplegado.** El modelo de Render no es el mismo que el de los resultados del Proyecto II. `build.sh` entrena solo con 2026, por la memoria y el tiempo de build del plan gratuito. Por eso el lateral del dashboard publicado, que lee `/metrics`, muestra cifras distintas:

| Modelo | Entrenamiento | Test | MAE | MAE del baseline | Mejora | R² |
| --- | --- | --- | --- | --- | --- | --- |
| Local (Proyecto II, 2024–2026) | 2024-01-01 → 2026-02-17 | 2026-02-18 → 2026-08-31 | 54,3 | 77,6 | −30,1 % | 0,928 |
| Render (solo 2026) | 2026-01-01 → 2026-07-13 | 2026-07-14 → 2026-08-31 | 75,1 | 131,0 | −42,7 % | 0,771 |

Las dos evaluaciones usan periodos de test distintos, así que no se comparan directamente. En ambos casos el modelo mejora claramente al baseline. Con menos historia, tanto el modelo como el baseline fallan más; por eso la predicción de un mismo día también cambia, por ejemplo 21.499 viajeros en Render frente a 25.922 en local para la línea 27 el 15/09/2026.

1. **Build (API):** `bash proyecto_iii/scripts/build.sh` → instala dependencias, descarga el CSV de 2026, limpia, comprueba la calidad y entrena el modelo.
2. **Variables de entorno:** las de `.env.example`.
   - En Render, la API usa IA real: `AI_PROVIDER=nvidia`, fijado en `render.yaml`.
   - `NVIDIA_API_KEY` se guarda como secreto en Render. Sin ella, la API no arranca.
   - En local, en los tests y en la CI se sigue usando `mock` por defecto.
   - En el dashboard, `API_URL` es la URL pública de la API.
3. **Start:**
   - API: `gunicorn proyecto_iii.app:app --bind 0.0.0.0:$PORT --workers 1 --timeout 150`. Health check: `/health`.
   - Dashboard: `streamlit run proyecto_iii/dashboard.py --server.port $PORT --server.address 0.0.0.0`.
4. **Smoke test** contra la URL pública (Git Bash):

   ```bash
   bash proyecto_iii/scripts/smoke_test.sh https://<url-de-la-api>
   ```

   Comprueba los cuatro endpoints: `/health`, `/analyze` (con `summary`), `/predict` (con `predicted_passengers`) y `/metrics`. Debe imprimir `OK`.
5. **Rollback:** en Render, *Events* → deploy anterior → *Rollback*; después, `git revert` del commit en `main`.

## Uso de asistentes de IA

Ver [`AI_USAGE.md`](AI_USAGE.md).
