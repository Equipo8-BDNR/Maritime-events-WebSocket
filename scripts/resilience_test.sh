#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/.."

DURATION="${1:-180}"
VICTIM="${2:-ais-cassandra3}"
STAMP="$(date +%Y%m%d_%H%M%S)"
LOG="evidence/resilience_${STAMP}.log"
CONSUMER_LOG="evidence/consumer_${STAMP}.log"

exec > >(tee "$LOG") 2>&1

status() { docker exec ais-cassandra1 nodetool status ais; }
total()  { uv run python scripts/verify_ingest.py --hours 2 | awk '/^TOTAL/{print $2}'; }

echo "== Prueba de resiliencia ($STAMP) =="
echo "Duración del consumidor: ${DURATION}s | nodo a tirar: ${VICTIM}"

echo; echo "== Eventos en raw_events ANTES =="
BEFORE="$(total)"; echo "$BEFORE"

echo; echo "== Estado inicial del clúster =="
status

uv run python scripts/live_consumer.py --duration "$DURATION" --workers 4 > "$CONSUMER_LOG" 2>&1 &
CONSUMER_PID=$!

sleep 40
echo; echo "== [t=40s] Se detiene ${VICTIM} =="
docker stop "$VICTIM" > /dev/null
sleep 5
status

sleep 40
echo; echo "== [t=85s] Se reinicia ${VICTIM} =="
docker start "$VICTIM" > /dev/null
T0=$(date +%s)
for _ in $(seq 1 60); do
  UN=$(status | grep -c '^UN')
  [ "$UN" -ge 4 ] && break
  sleep 5
done
echo "Nodos UN: ${UN} | recuperación: $(( $(date +%s) - T0 )) s"
status

wait "$CONSUMER_PID"
echo; echo "== Resumen del consumidor =="
if ! grep -q RESUMEN "$CONSUMER_LOG"; then
  echo "EL CONSUMIDOR FALLÓ. Últimas líneas de $CONSUMER_LOG:"
  tail -15 "$CONSUMER_LOG"
fi
sed -n '/RESUMEN/,$p' "$CONSUMER_LOG"
grep -c "Error definitivo" "$CONSUMER_LOG" | sed 's/^/Errores definitivos en log: /'

echo; echo "== Eventos en raw_events DESPUÉS =="
AFTER="$(total)"; echo "$AFTER"
RECIBIDOS="$(awk '/^Recibidos:/{print $2}' "$CONSUMER_LOG")"
echo "Nuevos en raw_events: $((AFTER - BEFORE)) | Recibidos por el consumidor: ${RECIBIDOS}"
if [ "$((AFTER - BEFORE))" -eq "${RECIBIDOS:--1}" ]; then
  echo "RESULTADO: SIN PÉRDIDA"
else
  echo "RESULTADO: REVISAR (no coinciden)"
fi
echo; echo "Evidencia guardada en $LOG"
