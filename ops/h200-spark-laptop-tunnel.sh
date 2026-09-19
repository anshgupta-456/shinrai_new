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
#   Forwards (H200-hosted → laptop localhost SSH LocalForward):
#     8900 Spark · 8910 genius OpenAI proxy · 8082 genius engine
#     8700 SIL · 8801 Hermes · 9010 Unlimited-OCR · 8210 GBrain
#     8211 ASR · 8209 ingest · 8829 PaddleOCR (optional)
#
# Then on the laptop:
#   source <(bash ops/h200-spark-product-cutover-env.sh)
#   # SHINRAI_GENIUS_URL=http://127.0.0.1:8910/v1  (Hermes/BE/Factory)
#   # OCR via tunnel: SIL_PRODUCT_OCR_URL=http://127.0.0.1:9010/v1/parse
#   # Hermes via tunnel: SHINRAI_AGENT_RUNTIME_URL_CORPORATE=http://127.0.0.1:8801
#   # GBrain via tunnel: SHINRAI_BRAIN_URL=http://127.0.0.1:8210
#   # SIL via tunnel: SIL_BASE_URL=http://127.0.0.1:8700
#   # ingest via tunnel: SHINRAI_INGEST_URL=http://127.0.0.1:8209
#
# Windows PowerShell equivalent (no bash required):
#   ssh -o BatchMode=yes -o ExitOnForwardFailure=yes -N `
#     -L 8900:127.0.0.1:8900 -L 8910:127.0.0.1:8910 -L 8082:127.0.0.1:8082 `
#     -L 8700:127.0.0.1:8700 -L 8801:127.0.0.1:8801 -L 9010:127.0.0.1:9010 `
#     -L 8210:127.0.0.1:8210 -L 8211:127.0.0.1:8211 -L 8209:127.0.0.1:8209 `
#     -L 8829:127.0.0.1:8829 `
#     anshgupta456ansh@192.168.2.69
set -euo pipefail

HOST="${H200_SSH_HOST:-anshgupta456ansh@192.168.2.69}"
SPARK_LOCAL="${H200_SPARK_LOCAL_PORT:-8900}"
GENIUS_LOCAL="${H200_GENIUS_LOCAL_PORT:-8910}"
GENIUS_ENGINE_LOCAL="${H200_GENIUS_ENGINE_LOCAL_PORT:-8082}"
FACTORY_VLM_LOCAL="${H200_FACTORY_VLM_LOCAL_PORT:-8083}"
SIL_LOCAL="${H200_SIL_LOCAL_PORT:-8700}"
HERMES_LOCAL="${H200_HERMES_LOCAL_PORT:-8801}"
# ONE RUNTIME PER PRODUCT (Edu⟂Corp by construction). Only corporate :8801 was
# forwarded, so Core resolved SHINRAI_AGENT_RUNTIME_URL_EDUCATION → :8802 against
# nothing and Education answered 503 — and Core refuses to fall back to another
# product's runtime, correctly, so this presented as "Education is broken" rather
# than as a missing tunnel.
HERMES_EDU_LOCAL="${H200_HERMES_EDU_LOCAL_PORT:-8802}"
HERMES_FACTORY_LOCAL="${H200_HERMES_FACTORY_LOCAL_PORT:-8805}"
HERMES_WARM_LOCAL="${H200_HERMES_WARM_LOCAL_PORT:-8899}"
# REVERSE: H200 → laptop. Core owns /internal/read and runs on THIS plane, so the
# agent's read tools (files_list / file_read / brain_search, E0) call back across
# this one. Every other forward here is laptop → H200; this is the only hop that
# goes the other way, which is why its absence was easy to miss.
CORE_REMOTE="${H200_CORE_REMOTE_PORT:-3001}"
OCR_LOCAL="${H200_OCR_LOCAL_PORT:-9010}"
GBRAIN_LOCAL="${H200_GBRAIN_LOCAL_PORT:-8210}"
ASR_LOCAL="${H200_ASR_LOCAL_PORT:-8211}"
INGEST_LOCAL="${H200_INGEST_LOCAL_PORT:-8209}"
PADDLE_LOCAL="${H200_PADDLE_LOCAL_PORT:-8829}"
SEARXNG_LOCAL="${H200_SEARXNG_LOCAL_PORT:-8230}"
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
  -L "${GENIUS_ENGINE_LOCAL}:127.0.0.1:8082"
  -L "${SIL_LOCAL}:127.0.0.1:8700"
  -L "${HERMES_LOCAL}:127.0.0.1:8801"
  -L "${HERMES_EDU_LOCAL}:127.0.0.1:8802"
  -L "${HERMES_FACTORY_LOCAL}:127.0.0.1:8805"
  -L "${HERMES_WARM_LOCAL}:127.0.0.1:8899"
  -R "${CORE_REMOTE}:127.0.0.1:3001"
  -L "${OCR_LOCAL}:127.0.0.1:9010"
  -L "${GBRAIN_LOCAL}:127.0.0.1:8210"
  -L "${ASR_LOCAL}:127.0.0.1:8211"
  -L "${INGEST_LOCAL}:127.0.0.1:8209"
  -L "${PADDLE_LOCAL}:127.0.0.1:8829"
  -L "${SEARXNG_LOCAL}:127.0.0.1:8230"
)

echo "[h200-spark-tunnel] ${HOST}"
echo "  localhost:${SPARK_LOCAL} → H200 127.0.0.1:8900 (Spark)"
echo "  localhost:${GENIUS_LOCAL} → H200 127.0.0.1:8910 (genius OpenAI proxy)"
echo "  localhost:${GENIUS_ENGINE_LOCAL} → H200 127.0.0.1:8082 (genius llama-server)"
echo "  localhost:${SIL_LOCAL} → H200 127.0.0.1:8700 (SIL, optional)"
echo "  localhost:${HERMES_LOCAL} → H200 127.0.0.1:8801 (Hermes)"
echo "  localhost:${OCR_LOCAL} → H200 127.0.0.1:9010 (Unlimited-OCR)"
echo "  localhost:${GBRAIN_LOCAL} → H200 127.0.0.1:8210 (GBrain)"
echo "  localhost:${ASR_LOCAL} → H200 127.0.0.1:8211 (ASR)"
echo "  localhost:${INGEST_LOCAL} → H200 127.0.0.1:8209 (ingest sidecar)"
echo "  localhost:${PADDLE_LOCAL} → H200 127.0.0.1:8829 (PaddleOCR)"
echo "  localhost:${SEARXNG_LOCAL} → H200 127.0.0.1:8230 (SearXNG web backend)"
echo "NOTE: if an older tunnel is already up WITHOUT :8083, stop it and restart this script —"
echo "      stale LocalForward sets omit Factory VLM and break laptop vision proofs."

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
