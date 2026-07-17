#!/usr/bin/env bash
# Factory model-pool controller.
#
# A 48GB workstation cannot safely keep the 12B vision model, Supernova, and
# the 26B product brain resident together. This controller makes ownership
# explicit and restores the product stack after an evaluation command.
#
# Usage on WS:
#   bash ops/ws-factory-model-pool.sh status
#   bash ops/ws-factory-model-pool.sh start gemma12b
#   bash ops/ws-factory-model-pool.sh run gemma12b -- <command> <args...>
#   bash ops/ws-factory-model-pool.sh restore
#
# Supernova is intentionally fail-closed: provide FACTORY_SUPERNOVA_START_CMD
# for the locally licensed/evaluation runner instead of guessing a launcher.
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
POOL_STATE="${HOME}/.shinrai/factory-model-pool"
SUPERNOVA_PORT="${FACTORY_SUPERNOVA_PORT:-8012}"

log() { printf '[factory-model-pool] %s\n' "$*"; }
die() { log "ERROR: $*" >&2; exit 1; }

stop_manual_models() {
  local pid_file pid
  for pid_file in \
    "${HOME}/.shinrai/factory-vision-12b-pool.pid" \
    "${HOME}/.shinrai/factory-vision-12b.pid" \
    "${HOME}/.shinrai/factory-supernova.pid"; do
    [[ -f "$pid_file" ]] || continue
    pid="$(cat "$pid_file" 2>/dev/null || true)"
    if [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
      for _ in 1 2 3 4 5; do
        kill -0 "$pid" 2>/dev/null || break
        sleep 1
      done
    fi
    rm -f "$pid_file"
  done
  sleep 2
}

stop_product_gpu_models() {
  docker stop llm-genius llm-qwopus llm-qwopus-genius llm-qwen9b 2>/dev/null || true
  docker rm -f llm-qwopus llm-qwopus-genius llm-qwen9b 2>/dev/null || true
}

clear_state() { rm -f "$POOL_STATE"; }

start_model() {
  local model="${1:-}"
  case "$model" in
    gemma12b)
      stop_manual_models
      stop_product_gpu_models
      bash "$REPO/ops/ws-factory-vision-12b.sh"
      ;;
    supernova7b)
      stop_manual_models
      stop_product_gpu_models
      [[ -n "${FACTORY_SUPERNOVA_START_CMD:-}" ]] || die "FACTORY_SUPERNOVA_START_CMD is required for the eval-only Supernova runner"
      bash -lc "$FACTORY_SUPERNOVA_START_CMD"
      ;;
    gemma26b|gemma|production)
      stop_manual_models
      bash "$REPO/ops/ws-llm-switch.sh" genius
      ;;
    *) die "unknown model '$model' (gemma12b|supernova7b|gemma26b)" ;;
  esac
  mkdir -p "$(dirname "$POOL_STATE")"
  printf '%s\n' "$model" >"$POOL_STATE"
  log "$model is active; all other Factory model lanes are stopped"
}

restore_product() {
  stop_manual_models
  bash "$REPO/ops/ws-llm-switch.sh" product
  clear_state
  log "product stack restored"
}

status() {
  printf 'active: '
  [[ -f "$POOL_STATE" ]] && cat "$POOL_STATE" || echo product-or-unknown
  nvidia-smi --query-gpu=memory.used,memory.free,memory.total --format=csv,noheader 2>/dev/null || true
  for port in 8003 8005 "$SUPERNOVA_PORT"; do
    printf ':%s ' "$port"
    curl -fsS --max-time 2 "http://127.0.0.1:${port}/v1/models" 2>/dev/null | head -c 180 || true
    echo
  done
}

case "${1:-status}" in
  start)
    [[ $# -eq 2 ]] || die "usage: $0 start <model>"
    start_model "$2"
    ;;
  run)
    [[ $# -ge 4 && "$3" == "--" ]] || die "usage: $0 run <model> -- <command> [args...]"
    model="$2"
    shift 3
    start_model "$model"
    trap 'restore_product' EXIT INT TERM
    "$@"
    ;;
  restore|product)
    restore_product
    ;;
  status)
    status
    ;;
  *) die "usage: $0 {start <model>|run <model> -- <command>|restore|status}" ;;
esac
