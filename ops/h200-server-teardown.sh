#!/usr/bin/env bash
# h200-server-teardown.sh — stop H200 compute plane (free GPU when cutover proves are done).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# On H200 (from the shinrai_new checkout):
#   bash ops/h200-server-teardown.sh              # stop GPU holders (Spark + Unlimited-OCR)
#   bash ops/h200-server-teardown.sh --all        # also stop Paddle / ingest / ASR (CPU)
#   bash ops/h200-server-teardown.sh --spark-only
#   bash ops/h200-server-teardown.sh --ocr-only
#
# Does NOT touch laptop/WS product plane (Core/FE/GBrain/Hermes).
# Re-start later: bash ops/h200-server-bringup.sh
set -euo pipefail

STOP_SPARK=1
STOP_OCR=1
STOP_PADDLE=0
STOP_INGEST=0
STOP_ASR=0

for arg in "$@"; do
  case "$arg" in
    --all)
      STOP_PADDLE=1
      STOP_INGEST=1
      STOP_ASR=1
      ;;
    --spark-only)
      STOP_OCR=0
      STOP_PADDLE=0
      STOP_INGEST=0
      STOP_ASR=0
      STOP_SPARK=1
      ;;
    --ocr-only)
      STOP_SPARK=0
      STOP_OCR=1
      STOP_PADDLE=0
      STOP_INGEST=0
      STOP_ASR=0
      ;;
    -h|--help)
      sed -n '2,16p' "$0"
      exit 0
      ;;
  esac
done

echo "H200 SERVER TEARDOWN"
echo "  spark=$STOP_SPARK ocr=$STOP_OCR paddle=$STOP_PADDLE ingest=$STOP_INGEST asr=$STOP_ASR"

kill_port() {
  local port="$1"
  if command -v fuser >/dev/null 2>&1; then
    fuser -k "${port}/tcp" 2>/dev/null || true
  fi
  # Best-effort ss/pid fallback
  if command -v ss >/dev/null 2>&1; then
    local pids
    pids="$(ss -ltnp 2>/dev/null | awk -v p=":${port}" '$4 ~ p {print}' | grep -oE 'pid=[0-9]+' | cut -d= -f2 | sort -u || true)"
    for pid in $pids; do
      kill "$pid" 2>/dev/null || true
    done
  fi
}

if [[ "$STOP_SPARK" == "1" ]]; then
  echo "== stop Spark gateway + engines =="
  pkill -f 'python -m spark_engine' 2>/dev/null || true
  pkill -f 'python -m spark' 2>/dev/null || true
  sleep 2
  for p in 8900 8901 8902 8903 8080 8081 8082 8083 8084 8085; do
    kill_port "$p"
  done
  sleep 1
fi

if [[ "$STOP_OCR" == "1" ]]; then
  echo "== stop Unlimited-OCR :9010 =="
  pkill -f 'h200-product-ocr-contract-shim.py' 2>/dev/null || true
  pkill -f 'uvicorn server:app --host 127.0.0.1 --port 9010' 2>/dev/null || true
  pkill -f 'uvicorn server:app --port 9010' 2>/dev/null || true
  kill_port 9010
fi

if [[ "$STOP_PADDLE" == "1" ]]; then
  echo "== stop Paddle :8829 =="
  pkill -f 'uvicorn server:app --host 127.0.0.1 --port 8829' 2>/dev/null || true
  kill_port 8829
fi

if [[ "$STOP_INGEST" == "1" ]]; then
  echo "== stop ingest :8209 =="
  pkill -f 'uvicorn shinrai_ingest.server:app --host 127.0.0.1 --port 8209' 2>/dev/null || true
  kill_port 8209
fi

if [[ "$STOP_ASR" == "1" ]]; then
  echo "== stop ASR :8211 =="
  pkill -f 'uvicorn shinrai_asr.server:app --host 127.0.0.1 --port 8211' 2>/dev/null || true
  kill_port 8211
fi

echo "== port check =="
for port in 8900 9010 8829 8209 8211; do
  if ss -ltn 2>/dev/null | grep -qE ":${port}\\b"; then
    echo "  :${port} STILL LISTENING"
  else
    echo "  :${port} down"
  fi
done

if command -v gpurun >/dev/null 2>&1; then
  echo "== GPU (via gpurun) =="
  gpurun nvidia-smi --query-gpu=index,memory.used,memory.total,utilization.gpu --format=csv,noheader 2>/dev/null \
    || echo "  (gpurun nvidia-smi unavailable)"
else
  echo "== GPU =="
  nvidia-smi --query-gpu=index,memory.used,memory.total,utilization.gpu --format=csv,noheader 2>/dev/null \
    || echo "  (nvidia-smi unavailable / no permission)"
fi

echo "H200 SERVER TEARDOWN OK"
echo "  bring back: bash ops/h200-server-bringup.sh"
