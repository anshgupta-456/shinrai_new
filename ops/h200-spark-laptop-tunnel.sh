#!/usr/bin/env bash
# h200-spark-laptop-tunnel.sh — SSH LocalForward from laptop → H200 loopback Spark plane.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Spark (and product OCR/ASR on H200) bind 127.0.0.1 only. LAN :8900 is refused.
# This tunnel is the laptop cutover path for Core SparkClient + GBrain spark backends.
#
# Usage:
#   bash ops/h200-spark-laptop-tunnel.sh              # foreground (Ctrl-C closes)
#   bash ops/h200-spark-laptop-tunnel.sh --background # nohup; PID in /tmp/h200-spark-tunnel.pid
#   bash ops/h200-spark-laptop-tunnel.sh --stop
#
# Defaults (override via env):
#   H200_SSH_HOST=anshgupta456ansh@192.168.2.69
#   Forwards: 8900 Spark · 8910 genius OpenAI proxy · 9010 Unlimited-OCR · 8211 ASR · 8209 ingest
#
# Then on the laptop:
#   source <(bash ops/h200-spark-product-cutover-env.sh)
#   # SHINRAI_GENIUS_URL=http://127.0.0.1:8910/v1  (Hermes/BE/Factory)
#   # OCR via tunnel: SIL_PRODUCT_OCR_URL=http://127.0.0.1:9010/v1/parse
#   # ingest via tunnel: SHINRAI_INGEST_URL=http://127.0.0.1:8209
#
# Windows PowerShell equivalent (no bash required):
#   ssh -o BatchMode=yes -o ExitOnForwardFailure=yes -N `
#     -L 8900:127.0.0.1:8900 -L 8910:127.0.0.1:8910 -L 9010:127.0.0.1:9010 `
#     -L 8211:127.0.0.1:8211 -L 8209:127.0.0.1:8209 `
#     anshgupta456ansh@192.168.2.69
set -euo pipefail

HOST="${H200_SSH_HOST:-anshgupta456ansh@192.168.2.69}"
SPARK_LOCAL="${H200_SPARK_LOCAL_PORT:-8900}"
GENIUS_LOCAL="${H200_GENIUS_LOCAL_PORT:-8910}"
OCR_LOCAL="${H200_OCR_LOCAL_PORT:-9010}"
ASR_LOCAL="${H200_ASR_LOCAL_PORT:-8211}"
INGEST_LOCAL="${H200_INGEST_LOCAL_PORT:-8209}"
PID_FILE="${H200_SPARK_TUNNEL_PID:-/tmp/h200-spark-tunnel.pid}"
MODE=foreground

for arg in "$@"; do
  case "$arg" in
    --background|-b) MODE=background ;;
    --stop)
      if [[ -f "$PID_FILE" ]]; then
        kill "$(cat "$PID_FILE")" 2>/dev/null || true
        rm -f "$PID_FILE"
        echo "[h200-spark-tunnel] stopped"
      else
        echo "[h200-spark-tunnel] no pid file ($PID_FILE)"
      fi
      exit 0
      ;;
    -h|--help)
      sed -n '2,30p' "$0"
      exit 0
      ;;
  esac
done

SSH_OPTS=(
  -o BatchMode=yes
  -o ExitOnForwardFailure=yes
  -o ServerAliveInterval=30
  -o ServerAliveCountMax=3
  -N
  -L "${SPARK_LOCAL}:127.0.0.1:8900"
  -L "${GENIUS_LOCAL}:127.0.0.1:8910"
  -L "${OCR_LOCAL}:127.0.0.1:9010"
  -L "${ASR_LOCAL}:127.0.0.1:8211"
  -L "${INGEST_LOCAL}:127.0.0.1:8209"
)

echo "[h200-spark-tunnel] ${HOST}"
echo "  localhost:${SPARK_LOCAL} → H200 127.0.0.1:8900 (Spark)"
echo "  localhost:${GENIUS_LOCAL} → H200 127.0.0.1:8910 (genius OpenAI proxy)"
echo "  localhost:${OCR_LOCAL} → H200 127.0.0.1:9010 (Unlimited-OCR bare)"
echo "  localhost:${ASR_LOCAL} → H200 127.0.0.1:8211 (ASR)"
echo "  localhost:${INGEST_LOCAL} → H200 127.0.0.1:8209 (ingest sidecar)"

if [[ "$MODE" == "background" ]]; then
  nohup ssh "${SSH_OPTS[@]}" "$HOST" >/tmp/h200-spark-tunnel.log 2>&1 &
  echo $! >"$PID_FILE"
  sleep 1
  if ! kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
    echo "[h200-spark-tunnel] FAILED — see /tmp/h200-spark-tunnel.log"
    exit 1
  fi
  echo "[h200-spark-tunnel] pid=$(cat "$PID_FILE") log=/tmp/h200-spark-tunnel.log"
  exit 0
fi

echo "[h200-spark-tunnel] foreground (Ctrl-C to close)"
exec ssh "${SSH_OPTS[@]}" "$HOST"
