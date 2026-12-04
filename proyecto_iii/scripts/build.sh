#!/usr/bin/env bash
set -euo pipefail
pip install -r proyecto_iii/requirements.txt
python -m proyecto_ii.ingest --start-date 2026-01-01 --end-date 2026-08-31 --output proyecto_ii/data/emt_train.csv
python -m proyecto_ii.pipeline_emt --input proyecto_ii/data/emt_train.csv --output-dir proyecto_ii/output/clean_train --max-error-rate 0.05
python -m proyecto_ii.check_metrics --metrics proyecto_ii/output/clean_train/metrics.json --max-error-rate 0.05 --min-rows-out 7000
python -m proyecto_ii.train --input proyecto_ii/output/clean_train/clean.csv --model proyecto_ii/models/demand_model.joblib --output-dir proyecto_ii/output/train
