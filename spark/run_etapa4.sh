#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "=== [1/3] Ejecutando Bronze Ingest (Cassandra -> Delta Bronze) ==="
bash "${SCRIPT_DIR}/submit.sh" 01_bronze_ingest.py

echo "=== [2/3] Ejecutando Silver Transform (Limpieza y Normalización) ==="
bash "${SCRIPT_DIR}/submit.sh" 02_silver_transform.py

echo "=== [3/3] Ejecutando Gold Analytics (Enriquecimiento y Agregaciones) ==="
bash "${SCRIPT_DIR}/submit.sh" 03_gold_analytics.py

echo "=== Pipeline Etapa 4 completado exitosamente ==="