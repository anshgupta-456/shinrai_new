#!/usr/bin/env bash
# ws-gpu-mesh-window.sh — GPU mutex: product genius OR mesh sidecar, never both.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# WS GPU LAW (founder): Corporate · Education · Factory ALL share ONE genius on :8003
# for agent + vision. TRELLIS mesh (~24GB) is MUTUALLY EXCLUSIVE — run only in an
# eval window when you want neural mesh previews, then restore product.
#
# Usage:
#   bash ops/ws-gpu-mesh-window.sh status
#   bash ops/ws-gpu-mesh-window.sh start    # stop genius, start mesh :8422
#   bash ops/ws-gpu-mesh-window.sh stop     # stop mesh, restore product stack
#   bash ops/ws-gpu-mesh-window.sh genius   # ensure product genius only (default)
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
MESH_DIR="${REPO}/projects/shinrai/factory/mesh"
MESH_PORT="${FACTORY_MESH_PORT:-8422}"
PID_FILE="${HOME}/.shinrai/factory-mesh.pid"
LOG_FILE="${HOME}/.shinrai/factory-mesh.log"
MIN_FREE="${FACTORY_MESH_MIN_FREE_MIB:-22000}"

log() { printf '[gpu-mesh] %s\n' "$*"; }

gpu_free() {
  nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits 2>/dev/null | head -1 | tr -d ' '
}

gpu_used() {
  nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | head -1 | tr -d ' '
}

mesh_running() {
  [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null
}

stop_mesh() {
  if mesh_running; then
    kill "$(cat "$PID_FILE")" 2>/dev/null || true
    rm -f "$PID_FILE"
    log "mesh sidecar stopped"
  fi
}

start_mesh() {
  stop_mesh
  log "Stopping product GPU chat models to free VRAM for TRELLIS…"
  docker stop llm-genius llm-qwopus llm-qwopus-genius 2>/dev/null || true
  sleep 3
  local free
  free=$(gpu_free)
  if [[ "${free:-0}" -lt "$MIN_FREE" ]]; then
    log "ERROR: only ${free} MiB free (need ${MIN_FREE}). Cannot start mesh."
    exit 1
  fi
  cd "$MESH_DIR"
  export FACTORY_TRELLIS_REPO="${FACTORY_TRELLIS_REPO:-/mnt/e/models/trellis2/TRELLIS.2}"
  export FACTORY_TRELLIS_WEIGHTS="${FACTORY_TRELLIS_WEIGHTS:-/mnt/e/models/trellis2/TRELLIS.2-4B}"
  export FACTORY_MESH_MIN_FREE_MIB="$MIN_FREE"
  nohup uv run uvicorn server:app --host 127.0.0.1 --port "$MESH_PORT" >>"$LOG_FILE" 2>&1 &
  echo $! >"$PID_FILE"
  sleep 2
  if curl -sf "http://127.0.0.1:${MESH_PORT}/health" >/dev/null; then
    log "mesh sidecar UP on :${MESH_PORT} (genius OFF — run '$0 stop' when done)"
  else
    log "mesh sidecar failed — see $LOG_FILE"
    exit 1
  fi
}

restore_genius() {
  stop_mesh
  log "Restoring product genius stack…"
  bash "$REPO/ops/ws-llm-switch.sh" product
  log "product genius restored (:8003 + :8004 qwopus)"
}

status() {
  echo "=== WS GPU allocation ==="
  echo "GPU used:  $(gpu_used) MiB | free: $(gpu_free) MiB"
  echo "llm-genius: $(docker inspect llm-genius --format '{{.State.Status}}' 2>/dev/null || echo absent)"
  echo "llm-qwopus: $(docker inspect llm-qwopus --format '{{.State.Status}}' 2>/dev/null || echo absent)"
  if mesh_running; then
    echo "factory-mesh: running pid=$(cat "$PID_FILE") :${MESH_PORT}"
    curl -sf "http://127.0.0.1:${MESH_PORT}/health" 2>/dev/null || echo "(health pending)"
  else
    echo "factory-mesh: stopped"
  fi
  echo ""
  echo "Products → genius :8003 (Corporate · Education · Factory vision)"
  echo "Mesh preview → :${MESH_PORT} (eval window only; mutually exclusive)"
}

case "${1:-status}" in
  start) start_mesh ;;
  stop) restore_genius ;;
  genius|product) restore_genius ;;
  status) status ;;
  *)
    echo "Usage: $0 {start|stop|genius|status}"
    exit 2
    ;;
esac
