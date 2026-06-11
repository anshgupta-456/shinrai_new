#!/usr/bin/env bash
# ws-llm-switch.sh — ONE chat model on :8003 at a time (48 GB card).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Hermes runtimes + product stack expect the chat LLM at http://127.0.0.1:8003/v1.
# embed (:8220) + rerank (:8221) ALWAYS stay up — GBrain needs them regardless of chat model.
#
# Usage (on WS as dev):
#   bash ops/ws-llm-switch.sh genius          # Gemma 4 26B-A4B QAT + mmproj (SHINRAI default)
#   bash ops/ws-llm-switch.sh north           # Cohere North-Mini-Code-1.0 (coding)
#   bash ops/ws-llm-switch.sh status
#
# North GGUF must exist — run ops/ws-north-mini-code.sh download first.
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/mnt/d/projects/shinrai-ws}"
# WSL non-login shells often run as root with HOME=/root — real llm-stack .env lives under dev.
WS_DEV_HOME="/home/dev"
LLM_STACK_DIR=""
LLM_ENV_FILE=""
for candidate in \
  "${LLM_STACK_DIR:-}" \
  "$WS_DEV_HOME/projects/shinrai-ws/deploy/llm-stack" \
  "${HOME:-/home/dev}/projects/shinrai-ws/deploy/llm-stack" \
  "$REPO/deploy/llm-stack"; do
  [[ -n "$candidate" && -f "$candidate/docker-compose.yml" ]] || continue
  if [[ -f "$candidate/.env" ]]; then
    LLM_STACK_DIR="$candidate"
    LLM_ENV_FILE="$candidate/.env"
    break
  fi
  [[ -z "$LLM_STACK_DIR" ]] && LLM_STACK_DIR="$candidate"
done
LLM_STACK_DIR="${LLM_STACK_DIR:-$WS_DEV_HOME/projects/shinrai-ws/deploy/llm-stack}"
LLM_ENV_FILE="${LLM_ENV_FILE:-$LLM_STACK_DIR/.env}"
ACTIVE_FILE="${SHINRAI_ACTIVE_LLM:-${WS_DEV_HOME}/.shinrai/active-llm}"
CHAT_PORT="${SHINRAI_CHAT_PORT:-8003}"

GENIUS_CONTAINER="${GENIUS_CONTAINER:-llm-genius}"
NORTH_CONTAINER="${NORTH_CONTAINER:-llm-north-code}"
NORTH_ARCHIVE="${NORTH_ARCHIVE_DIR:-/mnt/e/ai/models/north-mini-code-gguf}"
NORTH_GGUF="${NORTH_GGUF_FILE:-north-mini-code-Q4_K_M.gguf}"
NORTH_IMAGE="${NORTH_LLAMACPP_IMAGE:-llama-cpp-cohere2:cuda}"

log() { printf '[ws-llm-switch] %s\n' "$*"; }
die() { printf '[ws-llm-switch] ERROR: %s\n' "$*" >&2; exit 1; }

ensure_retrieval_stack() {
  if curl -fsS http://127.0.0.1:8220/health >/dev/null 2>&1 \
    && curl -fsS http://127.0.0.1:8221/health >/dev/null 2>&1; then
    return
  fi
  [[ -f "$LLM_ENV_FILE" ]] || die "embed/rerank down and $LLM_ENV_FILE missing — copy .env.example → .env in llm-stack"
  docker compose --env-file "$LLM_ENV_FILE" -f "$LLM_STACK_DIR/docker-compose.yml" up -d embed rerank >/dev/null
}

stop_chat_models() {
  docker rm -f "$NORTH_CONTAINER" >/dev/null 2>&1 || true
  if docker ps --format '{{.Names}}' | grep -qx "$GENIUS_CONTAINER"; then
    log "stopping $GENIUS_CONTAINER…"
    docker stop "$GENIUS_CONTAINER" >/dev/null
  fi
}

wait_health() {
  local url="http://127.0.0.1:${CHAT_PORT}/health"
  for _ in $(seq 1 90); do
    if curl -fsS "$url" >/dev/null 2>&1; then
      return 0
    fi
    sleep 3
  done
  return 1
}

start_genius() {
  ensure_retrieval_stack
  stop_chat_models
  log "starting Gemma genius ($GENIUS_CONTAINER) on :$CHAT_PORT…"
  local compose=(docker compose -f "$LLM_STACK_DIR/docker-compose.yml")
  [[ -f "$LLM_ENV_FILE" ]] && compose+=(--env-file "$LLM_ENV_FILE")
  # Force-recreate so KV cache flags / compose env changes apply (docker start is stale).
  "${compose[@]}" up -d --force-recreate llm-genius
  wait_health || die "$GENIUS_CONTAINER failed health on :$CHAT_PORT"
  mkdir -p "$(dirname "$ACTIVE_FILE")"
  echo "genius" >"$ACTIVE_FILE"
  local kv_k kv_v
  kv_k="$(grep -E '^GENIUS_CACHE_TYPE_K=' "$LLM_ENV_FILE" 2>/dev/null | cut -d= -f2- || echo q8_0)"
  kv_v="$(grep -E '^GENIUS_CACHE_TYPE_V=' "$LLM_ENV_FILE" 2>/dev/null | cut -d= -f2- || echo q4_0)"
  log "active=genius  endpoint=http://127.0.0.1:${CHAT_PORT}/v1  alias=shinrai-genius  KV=${kv_k}/${kv_v}"
}

start_north() {
  [[ -f "$NORTH_ARCHIVE/$NORTH_GGUF" ]] || die "North GGUF missing — run: bash $REPO/ops/ws-north-mini-code.sh download"
  docker image inspect "$NORTH_IMAGE" >/dev/null 2>&1 || die "image $NORTH_IMAGE missing — build deploy/llm-stack/Dockerfile.cohere2-llama"
  ensure_retrieval_stack
  stop_chat_models
  log "starting North-Mini-Code ($NORTH_CONTAINER) on :$CHAT_PORT…"
  docker run -d --name "$NORTH_CONTAINER" --gpus all \
    --network llm-stack-net \
    --restart unless-stopped \
    -p "127.0.0.1:${CHAT_PORT}:8080" \
    -v "$NORTH_ARCHIVE:/north-archive:ro" \
    "$NORTH_IMAGE" \
    -m "/north-archive/$NORTH_GGUF" \
    --alias north-mini-code \
    -ngl 999 -fa on -c 32768 -np 1 -ctk q8_0 -ctv q8_0 \
    --jinja --temp 1.0 --top-p 0.95 \
    -t 6 --host 0.0.0.0 --port 8080
  wait_health || { docker logs "$NORTH_CONTAINER" --tail 30 >&2; die "$NORTH_CONTAINER failed health on :$CHAT_PORT"; }
  mkdir -p "$(dirname "$ACTIVE_FILE")"
  echo "north" >"$ACTIVE_FILE"
  log "active=north  endpoint=http://127.0.0.1:${CHAT_PORT}/v1  alias=north-mini-code"
}

show_status() {
  local active="unknown"
  [[ -f "$ACTIVE_FILE" ]] && active="$(cat "$ACTIVE_FILE")"
  echo "active (recorded): $active"
  echo "chat endpoint:     http://127.0.0.1:${CHAT_PORT}/v1"
  docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}' | grep -E 'NAMES|llm-genius|llm-north|llm-embed|llm-rerank' || true
  nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader 2>/dev/null || true
}

case "${1:-status}" in
  genius|gemma|shinrai-genius) start_genius; show_status ;;
  north|north-mini-code|code)  start_north; show_status ;;
  status)                      show_status ;;
  *)
    die "usage: $0 {genius|north|status}"
    ;;
esac
