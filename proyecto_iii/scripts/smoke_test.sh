#!/usr/bin/env bash
set -euo pipefail
BASE=${1:-http://127.0.0.1:8000}
curl -sf --max-time 90 "$BASE/health" | grep -q status
curl -sf --max-time 90 -X POST "$BASE/analyze" -H 'Content-Type: application/json' \
  -d '{"date":"2026-09-15","line":"27"}' | grep -q summary
curl -sf --max-time 90 -X POST "$BASE/predict" -H 'Content-Type: application/json' \
  -d '{"rows":[{"date":"2026-09-15","line":"27","time_slot":"H08"}]}' | grep -q predicted_passengers
curl -sf --max-time 90 "$BASE/metrics" | grep -q requests_total
echo OK
