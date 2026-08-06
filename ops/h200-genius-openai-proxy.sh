#!/usr/bin/env bash
# h200-genius-openai-proxy.sh — start/stop the authenticated OpenAI genius proxy on H200.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# After Spark B1 has genius resident (loopback llama-server), run this on the H200:
#   bash ops/h200-genius-openai-proxy.sh          # foreground
#   bash ops/h200-genius-openai-proxy.sh --background
#   bash ops/h200-genius-openai-proxy.sh --stop
#   bash ops/h200-genius-openai-proxy.sh --status
#
# Publishes http://127.0.0.1:8910/v1 (Bearer = SHINRAI_SPARK_TOKEN).
# Laptop tunnels :8910 via ops/h200-spark-laptop-tunnel.sh then sets:
#   SHINRAI_GENIUS_URL=http://127.0.0.1:8910/v1
#   OPENAI_API_KEY=$SHINRAI_SPARK_TOKEN   # Hermes/BE Authorization
#
# Does NOT modify Spark Phase 3 ABI.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="$ROOT/ops/h200-genius-openai-proxy.py"
PID_FILE="${H200_GENIUS_PROXY_PID:-$HOME/.shinrai/genius-openai-proxy.pid}"
LOG_FILE="${H200_GENIUS_PROXY_LOG:-$HOME/.shinrai/genius-openai-proxy.log}"
PORT="${H200_GENIUS_PROXY_PORT:-8910}"

MODE=foreground
for arg in "$@"; do
  case "$arg" in
    --background|-b) MODE=background ;;
    --stop)
      if [[ -f "$PID_FILE" ]]; then
        kill "$(cat "$PID_FILE")" 2>/dev/null || true
        rm -f "$PID_FILE"
        echo "[genius-openai-proxy] stopped"
      else
        echo "[genius-openai-proxy] no pid file"
      fi
      exit 0
      ;;
    --status)
      if [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
        echo "[genius-openai-proxy] running pid=$(cat "$PID_FILE") port=$PORT"
        exit 0
      fi
      echo "[genius-openai-proxy] not running"
      exit 1
      ;;
    -h|--help)
      sed -n '2,20p' "$0"
      exit 0
      ;;
  esac
done

[[ -f "$PY" ]] || { echo "ERROR: missing $PY" >&2; exit 1; }
mkdir -p "$(dirname "$PID_FILE")" "$(dirname "$LOG_FILE")"

# Resolve token from env or H200 lab file (never print it).
if [[ -z "${SHINRAI_SPARK_TOKEN:-}" && -f "$HOME/.shinrai/spark-dev-tokens.txt" ]]; then
  SHINRAI_SPARK_TOKEN="$(awk -F: 'NF && $0 !~ /^#/ {print $1; exit}' "$HOME/.shinrai/spark-dev-tokens.txt" | tr -d '\r')"
  export SHINRAI_SPARK_TOKEN
fi
[[ -n "${SHINRAI_SPARK_TOKEN:-}" ]] || {
  echo "ERROR: set SHINRAI_SPARK_TOKEN (or ~/.shinrai/spark-dev-tokens.txt)" >&2
  exit 1
}
export H200_GENIUS_PROXY_PORT="$PORT"

if curl -sf --max-time 2 -H "Authorization: Bearer ${SHINRAI_SPARK_TOKEN}" \
  "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1; then
  echo "[genius-openai-proxy] already healthy on :${PORT}"
  exit 0
fi

if [[ "$MODE" == "background" ]]; then
  nohup python3 "$PY" >>"$LOG_FILE" 2>&1 &
  echo $! >"$PID_FILE"
  sleep 1
  if ! kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
    echo "ERROR: proxy failed to start — see $LOG_FILE" >&2
    exit 1
  fi
  # Wait for listen
  for i in $(seq 1 30); do
    if curl -sf --max-time 1 -H "Authorization: Bearer ${SHINRAI_SPARK_TOKEN}" \
      "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1; then
      echo "[genius-openai-proxy] UP :${PORT} (pid $(cat "$PID_FILE"))"
      exit 0
    fi
    sleep 0.5
  done
  echo "ERROR: proxy started but /health not ready — see $LOG_FILE" >&2
  exit 1
fi

exec python3 "$PY"
