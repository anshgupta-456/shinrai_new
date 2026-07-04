#!/usr/bin/env bash
# ws-gpu-ernie-window.sh — GPU mutex: product genius OR ERNIE 4.5 VL eval server.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Serves baidu/ERNIE-4.5-VL-28B-A3B-Paddle via FastDeploy wint4 on :8007 (48GB Ada path).
# Mutually exclusive with llm-genius :8003.
#
# Usage:
#   bash ops/ws-fastdeploy-setup.sh install   # once
#   bash ops/ws-gpu-ernie-window.sh start
#   bash ops/ws-gpu-ernie-window.sh stop
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
ERNIE_PORT="${FACTORY_ERNIE_PORT:-8007}"
METRICS_PORT="${FACTORY_ERNIE_METRICS_PORT:-8017}"
ENGINE_PORT="${FACTORY_ERNIE_ENGINE_PORT:-8018}"
PID_FILE="${HOME}/.shinrai/factory-ernie.pid"
LOG_FILE="${HOME}/.shinrai/factory-ernie.log"
MIN_FREE="${FACTORY_ERNIE_MIN_FREE_MIB:-18000}"
QUANT="${FACTORY_ERNIE_QUANT:-wint4}"
MODEL="${FACTORY_ERNIE_VL_MODEL:-baidu/ERNIE-4.5-VL-28B-A3B-Paddle}"
MODELS_ROOT="${SHINRAI_ERNIE_MODELS:-/mnt/e/models/ernie45}"
LOCAL_PADDLE="${MODELS_ROOT}/ERNIE-4.5-VL-28B-A3B-Paddle"
FD_VENV="${SHINRAI_FASTDEPLOY_VENV:-${HOME}/.venv-fastdeploy}"
FD_PY="${FD_VENV}/bin/python"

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

load_hf() {
  # shellcheck source=/dev/null
  source "$REPO/ops/ws-hf-auth.sh" 2>/dev/null || true
  if [[ -z "${HF_TOKEN:-}" && -f "${HOME}/.shinrai/hf.token" ]]; then
    HF_TOKEN="$(python3 -c "print(open('${HOME}/.shinrai/hf.token', encoding='utf-8').read().strip())")"
    export HF_TOKEN HUGGING_FACE_HUB_TOKEN="$HF_TOKEN"
  fi
}

resolve_model() {
  if [[ -d "$LOCAL_PADDLE" ]] && [[ -n "$(ls -A "$LOCAL_PADDLE" 2>/dev/null)" ]]; then
    echo "$LOCAL_PADDLE"
  else
    echo "$MODEL"
  fi
}

ensure_fastdeploy() {
  if [[ -x "$FD_PY" ]] && "$FD_PY" -c "import fastdeploy" 2>/dev/null; then return; fi
  log "FastDeploy missing — running ops/ws-fastdeploy-setup.sh install …"
  bash "$REPO/ops/ws-fastdeploy-setup.sh" install
}

stop_ernie() {
  if ernie_running; then
    kill "$(cat "$PID_FILE")" 2>/dev/null || true
    rm -f "$PID_FILE"
    log "ERNIE VL server stopped"
  fi
  pkill -f "fastdeploy.entrypoints.openai.api_server" 2>/dev/null || true
}

start_ernie() {
  stop_ernie
  load_hf
  # Prefer a fully mirrored local Paddle checkpoint (FastDeploy ModelScope CDN often fails SSL).
  export FD_MODEL_CACHE="${FD_MODEL_CACHE:-/mnt/e/models/fastdeploy-cache}"
  export FD_MODEL_DOWNLOAD_SOURCE="${FD_MODEL_DOWNLOAD_SOURCE:-HUGGINGFACE}"
  mkdir -p "$FD_MODEL_CACHE"
  if [[ ! -d "$LOCAL_PADDLE" ]] || [[ -z "$(ls -A "$LOCAL_PADDLE"/*.safetensors 2>/dev/null)" ]]; then
    log "Paddle weights missing at ${LOCAL_PADDLE} — run: python3 ops/ws-hf-download-bc.py (ERNIE-Paddle entry)"
  fi

  log "Stopping product GPU chat models to free VRAM for ERNIE VL…"
  docker stop llm-genius llm-qwopus llm-qwopus-genius 2>/dev/null || true
  pkill -f "vllm serve" 2>/dev/null || true
  sleep 3

  local free
  free=$(gpu_free)
  if [[ "${free:-0}" -lt "$MIN_FREE" ]]; then
    log "WARN: only ${free} MiB free (want ${MIN_FREE}). Using ${QUANT} …"
  fi

  ensure_fastdeploy
  local model_path
  model_path=$(resolve_model)
  log "Starting FastDeploy ERNIE VL on :${ERNIE_PORT} quant=${QUANT} model=${model_path} …"

  export ENABLE_V1_KVCACHE_SCHEDULER="${ENABLE_V1_KVCACHE_SCHEDULER:-1}"
  nohup "$FD_PY" -m fastdeploy.entrypoints.openai.api_server \
    --model "$model_path" \
    --port "$ERNIE_PORT" \
    --metrics-port "$METRICS_PORT" \
    --engine-worker-queue-port "$ENGINE_PORT" \
    --max-model-len "${FACTORY_ERNIE_MAX_LEN:-32768}" \
    --max-num-seqs "${FACTORY_ERNIE_MAX_SEQS:-8}" \
    --quantization "$QUANT" \
    --reasoning-parser ernie-45-vl \
    --tool-call-parser ernie-45-vl-thinking \
    --limit-mm-per-prompt '{"image": 4}' \
    --mm-processor-kwargs '{"image_max_pixels": 4194304}' \
    --gpu-memory-utilization "${FACTORY_ERNIE_GPU_UTIL:-0.90}" \
    >>"$LOG_FILE" 2>&1 &
  echo $! >"$PID_FILE"

  local i
  for i in $(seq 1 120); do
    if curl -sf "http://127.0.0.1:${ERNIE_PORT}/health" >/dev/null 2>&1 \
      || curl -sf "http://127.0.0.1:${ERNIE_PORT}/v1/models" >/dev/null 2>&1; then
      log "ERNIE VL UP on :${ERNIE_PORT} (${QUANT}, genius OFF — run '$0 stop' when done)"
      return 0
    fi
    sleep 5
  done
  log "ERNIE failed to become healthy — see $LOG_FILE"
  tail -40 "$LOG_FILE" 2>/dev/null || true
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
  echo "FastDeploy venv: ${FD_VENV} $([[ -x ${FD_PY} ]] && echo OK || echo missing)"
  if ernie_running; then
    echo "factory-ernie: running pid=$(cat "$PID_FILE") :${ERNIE_PORT} quant=${QUANT}"
    curl -sf "http://127.0.0.1:${ERNIE_PORT}/v1/models" 2>/dev/null | head -c 200 || echo "(health pending)"
    echo ""
  else
    echo "factory-ernie: stopped"
  fi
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
