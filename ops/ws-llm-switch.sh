#!/usr/bin/env bash
# ws-llm-switch.sh - enforce the single SHINRAI chat-model topology.
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
WS_DEV_HOME="/home/dev"
CHAT_PORT="${SHINRAI_CHAT_PORT:-8003}"
ACTIVE_FILE="${SHINRAI_ACTIVE_LLM:-${WS_DEV_HOME}/.shinrai/active-llm}"

LLM_STACK_DIR="${SHINRAI_LLM_STACK_DIR:-$REPO/deploy/llm-stack}"
LLM_ENV_FILE="${SHINRAI_LLM_ENV_FILE:-$LLM_STACK_DIR/.env}"
GENIUS_CONTAINER="llm-genius"

log() { printf '[ws-llm-switch] %s\n' "$*"; }
die() { printf '[ws-llm-switch] ERROR: %s\n' "$*" >&2; exit 1; }
command -v docker >/dev/null || die "docker missing"

wait_health() {
  local url="http://127.0.0.1:${CHAT_PORT}/health"
  for _ in $(seq 1 120); do
    curl -fsS "$url" >/dev/null 2>&1 && return 0
    sleep 3
  done
  return 1
}

start_genius() {
  [[ -f "$LLM_STACK_DIR/docker-compose.yml" ]] || die "missing LLM stack compose"
  local compose=(docker compose -f "$LLM_STACK_DIR/docker-compose.yml")
  [[ -f "$LLM_ENV_FILE" ]] && compose+=(--env-file "$LLM_ENV_FILE")
  log "starting Shinrai Models genius on :$CHAT_PORT"
  "${compose[@]}" up -d --force-recreate llm-genius
  wait_health || die "$GENIUS_CONTAINER failed health on :$CHAT_PORT"
  mkdir -p "$(dirname "$ACTIVE_FILE")"
  printf 'product\n' >"$ACTIVE_FILE"
}

show_status() {
  printf 'active (required): product\n'
  printf 'chat endpoint:    http://127.0.0.1:%s/v1\n' "$CHAT_PORT"
  docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}' |
    grep -E "NAMES|${GENIUS_CONTAINER}|llm-embed|llm-rerank" || true
  nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader 2>/dev/null || true
}

list_models() {
  cat <<'EOF'
registered product models:
  shinrai-genius  Shinrai Models local multimodal reasoning endpoint (:8003)
  shinrai-ovis-ocr Shinrai Models document extraction endpoint (:9011)

Third-party weight provenance is recorded in the model registry and licenses.
Alternative chat-model switch modes are intentionally unsupported.
EOF
}

case "${1:-status}" in
  product|genius|shinrai-genius)
    start_genius
    show_status
    ;;
  status) show_status ;;
  list) list_models ;;
  *) die "usage: $0 {product|genius|status|list}" ;;
esac
