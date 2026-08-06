#!/usr/bin/env bash
# Start GBrain :8210 with Spark embed/rerank backends (laptop cutover).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BRAIN="$ROOT/projects/shinrai/brain"
PID_FILE="${SHINRAI_GBRAIN_PID:-$HOME/.shinrai/gbrain.pid}"
LOG_FILE="${SHINRAI_GBRAIN_LOG:-$HOME/.shinrai/gbrain.log}"
TOKEN="${SHINRAI_SPARK_TOKEN:-shinrai-h200-cutover-lab}"

# Load cutover env
CUTOVER_ENV=""
if [[ -f "$HOME/.shinrai/spark-cutover.env" ]]; then
  CUTOVER_ENV="$HOME/.shinrai/spark-cutover.env"
elif [[ -n "${USERPROFILE:-}" && -f "$USERPROFILE/.shinrai/spark-cutover.env" ]]; then
  CUTOVER_ENV="$USERPROFILE/.shinrai/spark-cutover.env"
fi
if [[ -n "$CUTOVER_ENV" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$CUTOVER_ENV"
  set +a
fi

if curl -sf --max-time 2 "http://127.0.0.1:8210/health" >/dev/null 2>&1; then
  echo "[skip] gbrain already healthy :8210"
  echo "LAPTOP_GBRAIN_UP_OK"
  exit 0
fi

PY=""
if [[ -x "$BRAIN/.venv/Scripts/python.exe" ]]; then
  PY="$BRAIN/.venv/Scripts/python.exe"
elif [[ -x "$BRAIN/.venv/bin/python" ]]; then
  PY="$BRAIN/.venv/bin/python"
else
  echo "ERROR: no brain venv python" >&2
  exit 1
fi

mkdir -p "$(dirname "$PID_FILE")" "$(dirname "$LOG_FILE")"
export SHINRAI_EMBED_URL="${SHINRAI_EMBED_URL:-http://127.0.0.1:8900}"
export SHINRAI_EMBED_BACKEND="${SHINRAI_EMBED_BACKEND:-spark}"
export SHINRAI_RERANK_URL="${SHINRAI_RERANK_URL:-http://127.0.0.1:8900}"
export SHINRAI_RERANK_BACKEND="${SHINRAI_RERANK_BACKEND:-spark}"
export SHINRAI_SPARK_TOKEN="${SHINRAI_SPARK_TOKEN:-$TOKEN}"
export SHINRAI_SPARK_URL="${SHINRAI_SPARK_URL:-http://127.0.0.1:8900}"

cd "$BRAIN"
# Prefer uvicorn module via venv
if [[ -x "$BRAIN/.venv/Scripts/uvicorn.exe" ]]; then
  UV="$BRAIN/.venv/Scripts/uvicorn.exe"
elif [[ -x "$BRAIN/.venv/bin/uvicorn" ]]; then
  UV="$BRAIN/.venv/bin/uvicorn"
else
  UV="$PY -m uvicorn"
fi

echo "[start] gbrain :8210 embed=$SHINRAI_EMBED_BACKEND rerank=$SHINRAI_RERANK_BACKEND"
if [[ "$UV" == *"-m uvicorn" ]]; then
  nohup $PY -m uvicorn shinrai_gbrain.server:app --host 127.0.0.1 --port 8210 >>"$LOG_FILE" 2>&1 &
else
  nohup "$UV" shinrai_gbrain.server:app --host 127.0.0.1 --port 8210 >>"$LOG_FILE" 2>&1 &
fi
echo $! >"$PID_FILE"

for i in $(seq 1 40); do
  if curl -sf --max-time 1 "http://127.0.0.1:8210/health" >/dev/null 2>&1; then
    echo "[ok] gbrain UP :8210"
    echo "LAPTOP_GBRAIN_UP_OK"
    exit 0
  fi
  sleep 0.5
done
echo "ERROR: gbrain did not become healthy — see $LOG_FILE" >&2
tail -n 40 "$LOG_FILE" >&2 || true
exit 1
