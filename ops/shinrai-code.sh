#!/usr/bin/env bash
# ShinraiCode - local coding-agent facade over the active Shinrai Models gateway.
set -euo pipefail

WS="${SHINRAI_WS_HOST:-shristyverse-win}"
LOCAL_PORT="${SHINRAI_CODE_LOCAL_PORT:-8005}"
REMOTE_PORT="${SHINRAI_CODE_REMOTE_PORT:-8003}"
MODEL="${SHINRAI_CODE_MODEL:-shinrai-genius}"
ENDPOINT="http://127.0.0.1:${LOCAL_PORT}"

log() { printf '[ShinraiCode] %s\n' "$*"; }
die() { printf '[ShinraiCode] ERROR: %s\n' "$*" >&2; exit 1; }

tunnel_pid() {
  pgrep -f "ssh.*-L ${LOCAL_PORT}:127.0.0.1:${REMOTE_PORT}.*${WS}" | head -1 || true
}

open_tunnel() {
  curl -fsS "$ENDPOINT/v1/models" >/dev/null 2>&1 && return
  ssh -o BatchMode=yes -o ExitOnForwardFailure=yes -fN \
    -L "${LOCAL_PORT}:127.0.0.1:${REMOTE_PORT}" "$WS"
  for _ in $(seq 1 20); do
    curl -fsS "$ENDPOINT/v1/models" >/dev/null 2>&1 && return
    sleep 1
  done
  die "Shinrai Models gateway is not reachable through the tunnel"
}

close_tunnel() {
  local pid
  pid="$(tunnel_pid)"
  [[ -z "$pid" ]] || kill "$pid"
}

run_agent() {
  command -v open-codex >/dev/null || die "the pinned open-codex adapter is not installed"
  open_tunnel
  log "using $MODEL through the local Shinrai Models gateway"
  OLLAMA_BASE_URL="$ENDPOINT" open-codex --provider ollama --model "$MODEL" "$@"
}

case "${1:-status}" in
  run) shift; run_agent "$@" ;;
  connect) open_tunnel; log "connected at $ENDPOINT/v1" ;;
  disconnect) close_tunnel; log "disconnected" ;;
  status)
    printf 'model=%s tunnel=%s endpoint=' "$MODEL" "$(test -n "$(tunnel_pid)" && echo up || echo down)"
    curl -sS -o /dev/null -w '%{http_code}\n' "$ENDPOINT/v1/models" 2>/dev/null || printf 'unreachable\n'
    ;;
  *) die "usage: $0 {run [adapter args]|connect|disconnect|status}" ;;
esac
