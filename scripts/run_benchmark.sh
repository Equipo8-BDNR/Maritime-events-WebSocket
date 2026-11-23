#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/.."

STAMP="$(date +%Y%m%d_%H%M%S)"
LOG="evidence/loadtest_${STAMP}.log"
SECONDS_PER_RUN="${1:-30}"
exec > >(tee "$LOG") 2>&1

echo "== Benchmark de ingesta ($STAMP) | ${SECONDS_PER_RUN}s por corrida =="

echo; echo "##### A) Variando la tasa de entrada (8 workers) #####"
for rate in 500 1000 2000 4000; do
  echo; echo "--- rate=$rate workers=8 ---"
  uv run python scripts/load_test.py --rate "$rate" --workers 8 --seconds "$SECONDS_PER_RUN"
done

echo; echo "##### B) Variando los workers (2000 msg/s) #####"
for workers in 1 4 8 16; do
  echo; echo "--- rate=2000 workers=$workers ---"
  uv run python scripts/load_test.py --rate 2000 --workers "$workers" --seconds "$SECONDS_PER_RUN"
done

echo; echo "Evidencia guardada en $LOG"
