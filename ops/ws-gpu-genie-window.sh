#!/usr/bin/env bash
# ws-gpu-genie-window.sh — Factory InternVL C-lane (:8008) for sketch vision.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Serves OpenGVLab/InternVL2_5-8B (AgiBot GO-1 VLM family) for Factory
# sketch extraction when FACTORY_VISION_BACKEND=genie. Gemma 26B on :8003
# stays up for qa_review + Assistant; qwopus may pause during coresident.
#
# Usage:
#   bash ops/ws-gpu-genie-window.sh status
#   bash ops/ws-gpu-genie-window.sh coresident   # production hybrid (genius ON)
#   bash ops/ws-gpu-genie-window.sh start        # A/B eval — genius OFF
#   bash ops/ws-gpu-genie-window.sh stop
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
GENIE_PORT="${FACTORY_GENIE_PORT:-8008}"
PID_FILE="${HOME}/.shinrai/factory-genie.pid"
LOG_FILE="${HOME}/.shinrai/factory-genie.log"
MIN_FREE="${FACTORY_GENIE_MIN_FREE_MIB:-14000}"
MODEL="${FACTORY_GENIE_VL_MODEL:-OpenGVLab/InternVL2_5-8B}"
MODELS_ROOT="${SHINRAI_GENIE_MODELS:-/mnt/e/models/genie}"
LOCAL_MODEL="${MODELS_ROOT}/InternVL2_5-8B-Instruct"
LOCAL_MODEL_AWQ="${MODELS_ROOT}/InternVL2_5-8B-AWQ"
HF_AWQ="OpenGVLab/InternVL2_5-8B-AWQ"
VLLM_VENV="${SHINRAI_VLLM_VENV:-${HOME}/.venv-vllm}"
VLLM_BIN="${VLLM_VENV}/bin/vllm"
QWOPUS_STOPPED_FILE="${HOME}/.shinrai/factory-genie-qwopus-stopped"

log() { printf '[gpu-genie] %s\n' "$*"; }

gpu_free() {
  nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits 2>/dev/null | head -1 | tr -d ' '
}

gpu_total() {
  nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | head -1 | tr -d ' '
}

pause_qwopus_for_coresident() {
  if docker inspect llm-qwopus --format '{{.State.Running}}' 2>/dev/null | grep -q true; then
    docker stop llm-qwopus 2>/dev/null || true
    touch "$QWOPUS_STOPPED_FILE"
    log "Paused llm-qwopus (~4GB) for InternVL co-residence (PageAgent/fast-lane degraded)"
    sleep 2
  fi
}

restore_qwopus_if_paused() {
  if [[ -f "$QWOPUS_STOPPED_FILE" ]]; then
    rm -f "$QWOPUS_STOPPED_FILE"
    docker start llm-qwopus 2>/dev/null || bash "$REPO/ops/ws-llm-switch.sh" product
    log "Restored llm-qwopus"
  fi
}

compute_coresident_util() {
  local free total util
  free=$(gpu_free)
  total=$(gpu_total)
  if [[ -z "${free:-}" || -z "${total:-}" || "$total" -eq 0 ]]; then
    echo "${FACTORY_GENIE_GPU_UTIL:-0.18}"
    return
  fi
  # vLLM gpu_memory_utilization = fraction of TOTAL VRAM; leave 512 MiB headroom.
  util=$(python3 - <<PY
free = int("${free}")
total = int("${total}")
budget = max(0, free - 512)
u = budget / total
u = min(0.24, max(0.12, u))
print(f"{u:.3f}")
PY
)
  echo "$util"
}

launch_vllm() {
  local model_path="$1"
  local gpu_util="$2"
  local max_len="${3:-8192}"
  local -a extra=()
  if is_awq_model "$model_path"; then
    extra+=(--quantization awq --dtype half)
    log "AWQ quant lane (co-resident friendly)"
  fi
  log "Starting vLLM InternVL on :${GENIE_PORT} util=${gpu_util} max_len=${max_len} …"
  nohup "$VLLM_BIN" serve "$model_path" \
    --host 127.0.0.1 \
    --port "$GENIE_PORT" \
    --trust-remote-code \
    --max-model-len "$max_len" \
    --gpu-memory-utilization "$gpu_util" \
    "${extra[@]}" \
    >>"$LOG_FILE" 2>&1 &
  echo $! >"$PID_FILE"
}

genie_running() {
  [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null
}

resolve_model() {
  local coresident="${1:-0}"
  if [[ "$coresident" == "1" ]]; then
    if [[ -d "$LOCAL_MODEL_AWQ" ]] && [[ -n "$(ls -A "$LOCAL_MODEL_AWQ" 2>/dev/null)" ]]; then
      echo "$LOCAL_MODEL_AWQ"
      return
    fi
    echo "$HF_AWQ"
    return
  fi
  if [[ -d "$LOCAL_MODEL" ]] && [[ -n "$(ls -A "$LOCAL_MODEL" 2>/dev/null)" ]]; then
    echo "$LOCAL_MODEL"
  else
    echo "$MODEL"
  fi
}

is_awq_model() {
  [[ "$1" == *"-AWQ"* || "$1" == *"awq"* ]]
}

stop_genie() {
  if genie_running; then
    kill "$(cat "$PID_FILE")" 2>/dev/null || true
    rm -f "$PID_FILE"
    log "Genie VLM server stopped"
  fi
}

ensure_vllm() {
  if [[ -x "$VLLM_BIN" ]]; then return; fi
  log "Installing vLLM in ${VLLM_VENV} …"
  python3 -m venv "$VLLM_VENV"
  "$VLLM_VENV/bin/pip" install -U pip wheel
  "$VLLM_VENV/bin/pip" install vllm
}

wait_genie_up() {
  local label="$1"
  local i
  for i in $(seq 1 48); do
    if curl -sf "http://127.0.0.1:${GENIE_PORT}/v1/models" >/dev/null 2>&1; then
      log "Genie VLM UP on :${GENIE_PORT} (${label})"
      ensure_genie_bridge
      return 0
    fi
    sleep 5
  done
  log "Genie VLM failed — see $LOG_FILE"
  tail -30 "$LOG_FILE" 2>/dev/null || true
  return 1
}

ensure_genie_bridge() {
  # vLLM binds 127.0.0.1 only; shinrai-factory reaches host GPUs via host.docker.internal
  # → the docker-bridge gateway (172.17.0.1). Without this bridge, factory gets
  # genie_vision_failed: All connection attempts failed.
  local host_gw="${SHINRAI_DOCKER_HOST_GATEWAY:-172.17.0.1}"
  if ss -tlnp 2>/dev/null | grep -q "${host_gw}:${GENIE_PORT} "; then return; fi
  if ! command -v socat >/dev/null; then
    log "WARN: socat missing — factory container cannot reach :${GENIE_PORT} (install socat)"
    return
  fi
  setsid nohup socat "TCP-LISTEN:${GENIE_PORT},bind=${host_gw},fork,reuseaddr" "TCP:127.0.0.1:${GENIE_PORT}" >/dev/null 2>&1 < /dev/null &
  log "bridged ${host_gw}:${GENIE_PORT} → 127.0.0.1:${GENIE_PORT} (factory container reachability)"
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
  log "model=${model_path}"
  launch_vllm "$model_path" "${FACTORY_GENIE_GPU_UTIL:-0.90}" "${FACTORY_GENIE_MAX_LEN:-32768}"
  wait_genie_up "genius OFF — run '$0 stop' when done" || exit 1
  log "A/B/C: FACTORY_VISION_BACKEND=genie or run_ai_test_eval.py --abc"
}

start_coresident() {
  if genie_running; then
    log "Genie already running on :${GENIE_PORT}"
    return 0
  fi
  if ! curl -sf "http://127.0.0.1:8003/v1/models" >/dev/null 2>&1; then
    log "ERROR: llm-genius :8003 not healthy — run ops/ws-llm-switch.sh product first"
    exit 1
  fi
  pause_qwopus_for_coresident
  local free min_free=9000
  free=$(gpu_free)
  if [[ "${free:-0}" -lt "$min_free" ]]; then
    log "ERROR: only ${free} MiB free (need ~${min_free}) for InternVL beside genius"
    restore_qwopus_if_paused
    exit 1
  fi
  ensure_vllm
  local model_path gpu_util
  model_path=$(resolve_model 1)
  gpu_util=$(compute_coresident_util)
  log "Co-resident hybrid: genius :8003 ON, InternVL model=${model_path} util=${gpu_util}"
  launch_vllm "$model_path" "$gpu_util" "${FACTORY_GENIE_CORESIDENT_MAX_LEN:-32768}"
  if wait_genie_up "hybrid — genius qa + InternVL extract"; then
    log "Set FACTORY_VISION_BACKEND=genie and recreate shinrai-factory"
    return 0
  fi
  stop_genie
  restore_qwopus_if_paused
  exit 1
}

restore_genius() {
  stop_genie
  restore_qwopus_if_paused
  if ! curl -sf "http://127.0.0.1:8003/v1/models" >/dev/null 2>&1; then
    log "Restoring product genius stack…"
    bash "$REPO/ops/ws-llm-switch.sh" product
  fi
}

status() {
  echo "=== Genie C-lane / GPU ==="
  echo "GPU free: $(gpu_free) MiB"
  echo "llm-genius: $(docker inspect llm-genius --format '{{.State.Status}}' 2>/dev/null || echo absent)"
  echo "llm-qwopus: $(docker inspect llm-qwopus --format '{{.State.Status}}' 2>/dev/null || echo absent)"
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
  coresident|co-resident|hybrid) start_coresident ;;
  stop) restore_genius ;;
  genius|product) restore_genius ;;
  status) status ;;
  *)
    echo "Usage: $0 {coresident|start|stop|genius|status}"
    exit 2
    ;;
esac
