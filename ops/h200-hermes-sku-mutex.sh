#!/usr/bin/env bash
# h200-hermes-sku-mutex.sh — one Hermes gateway hot; the other two stay cold.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Spark already serializes the GPU (max_llm_residents=1). Hermes is CPU, but
# three always-on gateways still share genius :8910 and keep unused SKU state
# resident. This mutex is the Hermes analogue: Corporate in use → Education +
# Factory processes down (separate HERMES_HOME, never a shared runtime).
#
# Usage ON H200:
#   bash ops/h200-hermes-sku-mutex.sh status
#   bash ops/h200-hermes-sku-mutex.sh warm corporate
#   bash ops/h200-hermes-sku-mutex.sh warm education --with-server
#   bash ops/h200-hermes-sku-mutex.sh server
#
# Homes stay on disk. Switching SKU stops the previous gateway; SessionDB
# survives under ~/.shinrai/runtime/<product>. In-flight SSE on the stopped
# SKU dies (fail-closed). GBrain is NOT touched.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
BRINGUP="$ROOT/ops/h200-hermes-gbrain-bringup.sh"
WARM_PY="$ROOT/ops/h200-hermes-warm-server.py"
LOCK="${SHINRAI_HERMES_SKU_LOCK:-/tmp/shinrai-hermes-sku.lock}"
WARM_PORT="${SHINRAI_HERMES_WARM_PORT:-8899}"
LOG_DIR="${H200_SERVICE_LOG_DIR:-$HOME/logs}"
RUNTIME_ROOT="${SHINRAI_RUNTIME_ROOT:-$HOME/.shinrai/runtime}"
mkdir -p "$LOG_DIR"

die() { echo "ERROR: $*" >&2; exit 1; }
log() { printf '[hermes-sku] %s\n' "$*"; }

[[ -x "$BRINGUP" || -f "$BRINGUP" ]] || die "missing $BRINGUP"

port_of() {
  case "$1" in
    corporate) printf '%s' 8801 ;;
    education) printf '%s' 8802 ;;
    factory)   printf '%s' 8805 ;;
    *) die "unknown product '$1'" ;;
  esac
}

listening() { ss -ltn 2>/dev/null | grep -qE ":${1}\\b"; }
http_ok() { curl -sf --max-time 3 "$1" >/dev/null 2>&1; }

stop_product() {
  local product="$1"
  local port pidfile pid
  port="$(port_of "$product")"
  pidfile="$HOME/.shinrai/hermes-${product}.pid"
  if [[ -f "$pidfile" ]]; then
    pid="$(tr -d '\r\n' <"$pidfile" || true)"
    if [[ -n "$pid" ]]; then
      kill "$pid" 2>/dev/null || true
      sleep 0.4
      kill -9 "$pid" 2>/dev/null || true
    fi
    rm -f "$pidfile"
  fi
  fuser -k "${port}/tcp" 2>/dev/null || true
}

status() {
  local p port state
  echo "Hermes SKU mutex $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  printf '  %-12s %-6s %s\n' "PRODUCT" "PORT" "STATE"
  for p in corporate education factory; do
    port="$(port_of "$p")"
    if http_ok "http://127.0.0.1:${port}/health"; then
      state="HOT"
    elif listening "$port"; then
      state="LISTEN/unhealthy"
    else
      state="COLD"
    fi
    printf '  %-12s %-6s %s\n' "$p" "$port" "$state"
  done
  if http_ok "http://127.0.0.1:${WARM_PORT}/health"; then
    echo "  warm-server  ${WARM_PORT}   UP"
  else
    echo "  warm-server  ${WARM_PORT}   DOWN"
  fi
}

warm() {
  local want="$1"
  port_of "$want" >/dev/null
  exec 9>"$LOCK"
  if ! flock -w 90 9; then
    die "could not lock $LOCK"
  fi
  local p
  for p in corporate education factory; do
    if [[ "$p" != "$want" ]]; then
      stop_product "$p"
      log "cold $p :$(port_of "$p")"
    fi
  done
  if http_ok "http://127.0.0.1:$(port_of "$want")/health"; then
    log "already hot $want :$(port_of "$want")"
  else
    log "warming $want :$(port_of "$want")"
    # Same descriptor discipline: the bringup (and the gateway it daemonises)
    # must not inherit the mutex FD. The gateways happen to reassign fd 9 to
    # their own state.db today, so this is belt-and-braces — but a spawn that
    # inherits the mutex is exactly the failure fixed above, and relying on a
    # child to overwrite the descriptor is not a guarantee.
    env SHINRAI_RUNTIME_PRODUCT="$want" bash "$BRINGUP" --hermes-only 9>&-
  fi
  printf '%s\n' "$want" >"$RUNTIME_ROOT/.active-sku"
  chmod 600 "$RUNTIME_ROOT/.active-sku" 2>/dev/null || true
}

start_server() {
  if http_ok "http://127.0.0.1:${WARM_PORT}/health"; then
    log "warm-server already :${WARM_PORT}"
    return 0
  fi
  [[ -f "$WARM_PY" ]] || die "missing $WARM_PY"
  local py=""
  if [[ -x "$ROOT/projects/shinrai/agents/hermes/.venv/bin/python" ]]; then
    py="$ROOT/projects/shinrai/agents/hermes/.venv/bin/python"
  else
    py="$(command -v python3 || command -v python || true)"
  fi
  [[ -n "$py" ]] || die "python3 required for hermes warm-server"
  mkdir -p "$HOME/.shinrai"
  # 9>&- is load-bearing: warm() holds the SKU mutex on FD 9 (exec 9>"$LOCK";
  # flock 9). Without closing it here the warm server INHERITS that descriptor
  # and, being long-lived, holds the flock forever. Every subsequent
  # POST /v1/runtime/warm then blocks the full `flock -w 90`, the server's own
  # 90s subprocess timeout fires first, and the caller gets 504 — the service
  # deadlocking against a lock it is itself holding. Observed live 2026-08-30:
  # PID of h200-hermes-warm-server.py had fd9 -> /tmp/shinrai-hermes-sku.lock,
  # and Core's ensureHermesRuntime surfaced it as agent_runtime_unavailable.
  nohup "$py" "$WARM_PY" 9>&- >"$LOG_DIR/hermes-sku-warm.log" 2>&1 &
  echo $! >"$HOME/.shinrai/hermes-sku-warm.pid"
  local i
  for i in $(seq 1 20); do
    if http_ok "http://127.0.0.1:${WARM_PORT}/health"; then
      log "warm-server UP :${WARM_PORT} after ${i}s"
      return 0
    fi
    sleep 0.3
  done
  die "warm-server not healthy — see $LOG_DIR/hermes-sku-warm.log"
}

MODE="${1:-status}"
PRODUCT="${2:-}"
WITH_SERVER=0
shift $(( $# > 0 ? 1 : 0 )) || true
while [[ $# -gt 0 ]]; do
  case "$1" in
    corporate|education|factory) PRODUCT="$1" ;;
    --with-server) WITH_SERVER=1 ;;
    *) die "unknown arg $1" ;;
  esac
  shift
done

case "$MODE" in
  status) status ;;
  warm)
    [[ -n "$PRODUCT" ]] || die "warm <corporate|education|factory>"
    warm "$PRODUCT"
    if [[ "$WITH_SERVER" == "1" ]]; then
      start_server
    fi
    status
    ;;
  server) start_server ;;
  -h|--help) sed -n '2,22p' "$0" ;;
  *) die "usage: $0 status|warm <sku>|server [--with-server]" ;;
esac
