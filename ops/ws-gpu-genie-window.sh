#!/usr/bin/env bash
# ws-gpu-genie-window.sh — GPU mutex: product genius OR Genie C-lane VLM (:8008).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Serves OpenGVLab/InternVL2_5-8B-Instruct (AgiBot GO-1 VLM family) for Factory
# A/B/C eval lane C. Mutually exclusive with llm-genius :8003 on 48GB Ada.
#
# Usage:
#   bash ops/ws-gpu-genie-window.sh status
#   bash ops/ws-gpu-genie-window.sh start
#   bash ops/ws-gpu-genie-window.sh stop
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
GENIE_PORT="${FACTORY_GENIE_PORT:-8008}"
PID_FILE="${HOME}/.shinrai/factory-genie.pid"
LOG_FILE="${HOME}/.shinrai/factory-genie.log"
MIN_FREE="${FACTORY_GENIE_MIN_FREE_MIB:-14000}"
MODEL="${FACTORY_GENIE_VL_MODEL:-OpenGVLab/InternVL2_5-8B-Instruct}"
MODELS_ROOT="${SHINRAI_GENIE_MODELS:-/mnt/e/models/genie}"
LOCAL_MODEL="${MODELS_ROOT}/InternVL2_5-8B-Instruct"

log() { printf '[gpu-genie] %s\n' "$*"; }

gpu_free() {
  nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits 2>/dev/null | head -1 | tr -d ' '
}

genie_running() {
  [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null
}

resolve_model() {
  if [[ -d "$LOCAL_MODEL" ]] && [[ -n "$(ls -A "$LOCAL_MODEL" 2>/dev/null)" ]]; then
    echo "$LOCAL_MODEL"
  else
    echo "$MODEL"
  fi
}

stop_genie() {
  if genie_running; then
    kill "$(cat "$PID_FILE")" 2>/dev/null || true
    rm -f "$PID_FILE"
    log "Genie VLM server stopped"
  fi
}

ensure_vllm() {
  if python3 -c "import vllm" 2>/dev/null; then return; fi
  log "Installing vLLM for InternVL serve …"
  if command -v uv >/dev/null 2>&1; then
    uv pip install --system vllm 2>/dev/null || uv pip install vllm
  else
    pip3 install --user vllm
    export PATH="${HOME}/.local/bin:${PATH}"
  fi
}

start_genie() {
  stop_genie
  log "Stopping product GPU chat models …"
  docker stop llm-genius llm-qwopus llm-qwopus-genius 2>/dev/null || true
  sleep 3
  local free
  free=$(gpu_free)
  if [[ "${free:-0}" -lt "$MIN_FREE" ]]; then
    log "WARN: only ${free} MiB free (want ${MIN_FREE})"
  fi
  ensure_vllm
  local model_path
  model_path=$(resolve_model)
  log "Starting vLLM InternVL on :${GENIE_PORT} model=${model_path} …"
  nohup vllm serve "$model_path" \
    --host 127.0.0.1 \
    --port "$GENIE_PORT" \
    --trust-remote-code \
    --max-model-len "${FACTORY_GENIE_MAX_LEN:-16384}" \
    --gpu-memory-utilization "${FACTORY_GENIE_GPU_UTIL:-0.90}" \
    >>"$LOG_FILE" 2>&1 &
  echo $! >"$PID_FILE"
  local i
  for i in $(seq 1 48); do
    if curl -sf "http://127.0.0.1:${GENIE_PORT}/v1/models" >/dev/null 2>&1; then
      log "Genie VLM UP on :${GENIE_PORT} (genius OFF — run '$0 stop' when done)"
      log "A/B/C: FACTORY_VISION_BACKEND=genie or run_ai_test_eval.py --abc"
      return 0
    fi
    sleep 5
  done
  log "Genie VLM failed — see $LOG_FILE"
  tail -30 "$LOG_FILE" 2>/dev/null || true
  exit 1
}

restore_genius() {
  stop_genie
  log "Restoring product genius stack…"
  bash "$REPO/ops/ws-llm-switch.sh" product
}

status() {
  echo "=== Genie C-lane / GPU ==="
  echo "GPU free: $(gpu_free) MiB"
  echo "llm-genius: $(docker inspect llm-genius --format '{{.State.Status}}' 2>/dev/null || echo absent)"
  if genie_running; then
    echo "factory-genie: running pid=$(cat "$PID_FILE") :${GENIE_PORT}"
    curl -sf "http://127.0.0.1:${GENIE_PORT}/v1/models" 2>/dev/null | head -c 200 || true
    echo ""
  else
    echo "factory-genie: stopped"
  fi
  echo "C-lane: InternVL2.5-8B :${GENIE_PORT} (AgiBot Genie Sim eval family)"
}

case "${1:-status}" in
  start) start_genie ;;
  stop) restore_genius ;;
  genius|product) restore_genius ;;
  status) status ;;
  *)
    echo "Usage: $0 {start|stop|genius|status}"
    exit 2
    ;;
esac
