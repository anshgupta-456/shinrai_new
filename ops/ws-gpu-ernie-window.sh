#!/usr/bin/env bash
# ws-gpu-ernie-window.sh — GPU mutex: product genius OR ERNIE 4.5 VL eval server.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Serves baidu/ERNIE-4.5-VL-28B-A3B-Thinking via FastDeploy wint8 on :8007
# (48GB Ada path per Baidu docs). Mutually exclusive with llm-genius :8003.
#
# Usage:
#   bash ops/ws-gpu-ernie-window.sh status
#   bash ops/ws-gpu-ernie-window.sh start    # stop genius, start ERNIE :8007
#   bash ops/ws-gpu-ernie-window.sh stop     # stop ERNIE, restore product
#   bash ops/ws-gpu-ernie-window.sh genius   # ensure product genius only
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
ERNIE_PORT="${FACTORY_ERNIE_PORT:-8007}"
PID_FILE="${HOME}/.shinrai/factory-ernie.pid"
LOG_FILE="${HOME}/.shinrai/factory-ernie.log"
MIN_FREE="${FACTORY_ERNIE_MIN_FREE_MIB:-42000}"
MODEL="${FACTORY_ERNIE_VL_MODEL:-baidu/ERNIE-4.5-VL-28B-A3B-Thinking}"
MODELS_ROOT="${SHINRAI_ERNIE_MODELS:-/mnt/e/models/ernie45}"
LOCAL_MODEL="${MODELS_ROOT}/ERNIE-4.5-VL-28B-A3B-Thinking"

log() { printf '[gpu-ernie] %s\n' "$*"; }

gpu_free() {
  nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits 2>/dev/null | head -1 | tr -d ' '
}

gpu_used() {
  nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | head -1 | tr -d ' '
}

ernie_running() {
  [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null
}

resolve_model() {
  if [[ -d "$LOCAL_MODEL" ]] && [[ -n "$(ls -A "$LOCAL_MODEL" 2>/dev/null)" ]]; then
    echo "$LOCAL_MODEL"
  else
    echo "$MODEL"
  fi
}

stop_ernie() {
  if ernie_running; then
    kill "$(cat "$PID_FILE")" 2>/dev/null || true
    rm -f "$PID_FILE"
    log "ERNIE VL server stopped"
  fi
}

ensure_fastdeploy() {
  if python3 -c "import fastdeploy" 2>/dev/null; then return; fi
  log "Installing FastDeploy (ERNIE serve path)…"
  if command -v uv >/dev/null 2>&1; then
    uv pip install --system fastdeploy-gpu-python 2>/dev/null || uv pip install fastdeploy-gpu-python
  else
    pip3 install --user fastdeploy-gpu-python
    export PATH="${HOME}/.local/bin:${PATH}"
  fi
}

start_ernie() {
  stop_ernie
  log "Stopping product GPU chat models to free VRAM for ERNIE VL…"
  docker stop llm-genius llm-qwopus llm-qwopus-genius 2>/dev/null || true
  sleep 3
  local free
  free=$(gpu_free)
  if [[ "${free:-0}" -lt "$MIN_FREE" ]]; then
    log "WARN: only ${free} MiB free (want ${MIN_FREE}). Trying wint8 anyway…"
  fi
  ensure_fastdeploy
  local model_path
  model_path=$(resolve_model)
  log "Starting FastDeploy ERNIE VL on :${ERNIE_PORT} model=${model_path} …"
  nohup python3 -m fastdeploy.entrypoints.openai.api_server \
    --model "$model_path" \
    --max-model-len "${FACTORY_ERNIE_MAX_LEN:-32768}" \
    --max-num-seqs "${FACTORY_ERNIE_MAX_SEQS:-4}" \
    --port "$ERNIE_PORT" \
    --quantization wint8 \
    --reasoning-parser ernie-45-vl-thinking \
    --tool-call-parser ernie-45-vl-thinking \
    --mm-processor-kwargs '{"image_max_pixels": 4194304}' \
    >>"$LOG_FILE" 2>&1 &
  echo $! >"$PID_FILE"
  local i
  for i in $(seq 1 60); do
    if curl -sf "http://127.0.0.1:${ERNIE_PORT}/v1/models" >/dev/null 2>&1; then
      log "ERNIE VL UP on :${ERNIE_PORT} (genius OFF — run '$0 stop' when done)"
      log "Set FACTORY_VISION_BACKEND=ernie and redeploy factory for A/B eval"
      return 0
    fi
    sleep 5
  done
  log "ERNIE failed to become healthy — see $LOG_FILE"
  tail -30 "$LOG_FILE" 2>/dev/null || true
  exit 1
}

restore_genius() {
  stop_ernie
  log "Restoring product genius stack…"
  bash "$REPO/ops/ws-llm-switch.sh" product
  log "product genius restored (:8003 + :8004 qwopus)"
}

status() {
  echo "=== WS GPU / ERNIE window ==="
  echo "GPU used:  $(gpu_used) MiB | free: $(gpu_free) MiB"
  echo "llm-genius: $(docker inspect llm-genius --format '{{.State.Status}}' 2>/dev/null || echo absent)"
  if ernie_running; then
    echo "factory-ernie: running pid=$(cat "$PID_FILE") :${ERNIE_PORT}"
    curl -sf "http://127.0.0.1:${ERNIE_PORT}/v1/models" 2>/dev/null | head -c 200 || echo "(health pending)"
    echo ""
  else
    echo "factory-ernie: stopped"
  fi
  echo ""
  echo "Default vision: Gemma 26B genius :8003 (FACTORY_VISION_BACKEND=gemma)"
  echo "ERNIE eval:     FastDeploy wint8 :${ERNIE_PORT} (mutually exclusive)"
}

case "${1:-status}" in
  start) start_ernie ;;
  stop) restore_genius ;;
  genius|product) restore_genius ;;
  status) status ;;
  *)
    echo "Usage: $0 {start|stop|genius|status}"
    exit 2
    ;;
esac
