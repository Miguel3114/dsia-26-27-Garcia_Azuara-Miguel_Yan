# DSIA 2026-2027 — Miguel García

Repositorio de la asignatura **Desarrollo de Soluciones de IA**.

**Entorno:** Python 3.12.

## Proyectos

### Proyecto I — Programación avanzada en Python

- **Parte A:** carga y validación de datos de ventas.
- **Parte B:** carga, validación y métricas de demanda de viajeros EMT Madrid.

[Documentación del Proyecto I](proyecto_i/README.md)

### Proyecto II — Automatización e integración de servicios

Pipeline de datos EMT Madrid, control de calidad, entrenamiento de `RandomForestRegressor`, predicción de demanda por línea, fecha y franja, cliente de IA con proveedor `mock`, Hugging Face o NVIDIA Nemotron, tests y automatización mediante Bash.

- [Documentación y comandos del Proyecto II](proyecto_ii/README.md)
- [Declaración de uso de IA del Proyecto II](proyecto_ii/AI_USAGE.md)

### Proyecto III — Desarrollo End-to-End (Trabajo Final)

Amplía el Proyecto II con una API Flask (`/health`, `/metrics`, `/predict` y `/analyze`) que predice la demanda de una línea y un día y la explica con IA (`mock` o NVIDIA Nemotron), un dashboard en Streamlit que consume esa API y el despliegue en Render (`render.yaml`): [API](https://dsia-emt-api.onrender.com/health) · [dashboard](https://dsia-emt-dashboard.onrender.com).

- [Documentación y comandos del Proyecto III](proyecto_iii/README.md)
- [Declaración de uso de IA del Proyecto III](proyecto_iii/AI_USAGE.md)

## Pruebas

Desde la raíz y con las dependencias instaladas:

```bash
python -m pytest -q -c pytest.ini
```

El workflow [GitHub Actions](.github/workflows/ci.yml) ejecuta los tests de los tres proyectos.
