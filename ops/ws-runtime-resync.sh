#!/usr/bin/env bash
# ws-runtime-resync.sh — kill stale gateways, resync API keys, restart runtimes + core-be.
# Fixes "Invalid API key" agent turns when root/dev gateways compete or keys drift.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
set -euo pipefail

SCRIPT_DIR="${BASH_SOURCE[0]%/*}"
[[ "$SCRIPT_DIR" != "${BASH_SOURCE[0]}" ]] || SCRIPT_DIR=.
# shellcheck source=ops/lib/ws-product-env.sh
source "$SCRIPT_DIR/lib/ws-product-env.sh"
shinrai_reexec_clean_launcher "${BASH_SOURCE[0]}" "$@"
SCRIPT_DIR="$(cd -P -- "$SCRIPT_DIR" && pwd -P)"

REPO="${SHINRAI_WS_ROOT:-$HOME/projects/shinrai-ws}"
ENV_FILE="${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}"
RUNTIME_ROOT="${SHINRAI_RUNTIME_ROOT:-$HOME/.shinrai/runtime}"
MK_HOME="$REPO/projects/shinrai/agents/runtime/mk-home.sh"
RUN_API="$REPO/projects/shinrai/agents/runtime/run-api-server.sh"
SHINRAI_HERMES_VENV="${SHINRAI_HERMES_VENV:-$HOME/.shinrai/hermes-venv}"

log() { printf '[runtime-resync] %s\n' "$*"; }
die() { printf '[runtime-resync] ERROR: %s\n' "$*" >&2; exit 1; }

[[ -x "$MK_HOME" ]] || die "missing $MK_HOME"
shinrai_load_core_compose_contract "$ENV_FILE" || die "unsafe Core env/bootstrap contract rejected"

RUNTIME_PORT_CORPORATE="${RUNTIME_PORT_CORPORATE:-8801}"
RUNTIME_PORT_EDUCATION="${RUNTIME_PORT_EDUCATION:-8802}"
RUNTIME_PORT_CORPORATE_FAST="${RUNTIME_PORT_CORPORATE_FAST:-8803}"
RUNTIME_PORT_EDUCATION_FAST="${RUNTIME_PORT_EDUCATION_FAST:-8804}"

log "stopping all hermes gateways (root + dev stale procs)…"
shinrai_stop_runtime_gateways || die "could not prove stale runtimes stopped"
sleep 3

AI_GATEWAY_URL="${SHINRAI_AI_BASE_URL:-}"
GENIUS_URL="${SHINRAI_GENIUS_URL:-${AI_GATEWAY_URL:-http://127.0.0.1:8003/v1}}"
FASTLANE_URL="${SHINRAI_FASTLANE_URL:-${AI_GATEWAY_URL:-http://127.0.0.1:8004/v1}}"
GENIUS_MODEL="${SHINRAI_GENIUS_MODEL:-shinrai-genius}"
FASTLANE_MODEL="${SHINRAI_FASTLANE_MODEL:-shinrai-fast}"
SHINRAI_RUNTIME_BIND_HOST="${SHINRAI_RUNTIME_BIND_HOST:-0.0.0.0}"
SEARXNG_URL="${SHINRAI_SEARXNG_URL:-${SEARXNG_URL:-http://127.0.0.1:8230}}"
SHINRAI_FASTLANE_URL="$FASTLANE_URL"
SHINRAI_GENIUS_MODEL="$GENIUS_MODEL"
SHINRAI_FASTLANE_MODEL="$FASTLANE_MODEL"
shinrai_build_runtime_child_env

sync_runtime() {
  local label="$1"
  local port="$2"
  local product="$3"
  local model_url="$4"
  local model_name="$5"
  local home="$RUNTIME_ROOT/$label"
  local key_var
  local key
  key_var="RUNTIME_KEY_$(printf '%s' "$label" | tr '[:lower:]-' '[:upper:]_')"
  key="${!key_var:-}"

  if [[ -z "$key" ]]; then
    key="$(env -i "${SHINRAI_RUNTIME_CHILD_ENV[@]}" \
      "SHINRAI_RUNTIME_BIND_HOST=${SHINRAI_RUNTIME_BIND_HOST:-0.0.0.0}" \
      "SHINRAI_CORE_INTERNAL_URL=${SHINRAI_CORE_INTERNAL_URL:-http://127.0.0.1:3001/internal/read}" \
      bash "$MK_HOME" "$home" "$product" "$model_url" "$port" "$model_name" \
      3<<<"" 4<<<"${SHINRAI_MOAT_SECRET:-}" 5<<<"${SHINRAI_RUNTIME_SERVICE_KEY:-}")"
    shinrai_upsert_env_value "$ENV_FILE" "$key_var" "$key" \
      || die "failed to persist $key_var"
    log "minted ${key_var}"
  else
    env -i "${SHINRAI_RUNTIME_CHILD_ENV[@]}" \
      "SHINRAI_RUNTIME_BIND_HOST=${SHINRAI_RUNTIME_BIND_HOST:-0.0.0.0}" \
      "SHINRAI_CORE_INTERNAL_URL=${SHINRAI_CORE_INTERNAL_URL:-http://127.0.0.1:3001/internal/read}" \
      bash "$MK_HOME" "$home" "$product" "$model_url" "$port" "$model_name" \
      3<<<"$key" 4<<<"${SHINRAI_MOAT_SECRET:-}" 5<<<"${SHINRAI_RUNTIME_SERVICE_KEY:-}" >/dev/null
    log "synced ${key_var} → home .env"
  fi
  printf -v "$key_var" '%s' "$key"
  export -n "${key_var?}" 2>/dev/null || true
  rm -f "$home/gateway.pid" "$home/gateway.lock"
}

RUNTIME_LABELS=(corporate education)
RUNTIME_PORTS=("$RUNTIME_PORT_CORPORATE" "$RUNTIME_PORT_EDUCATION")
sync_runtime corporate "$RUNTIME_PORT_CORPORATE" corporate "$GENIUS_URL" "$GENIUS_MODEL"
sync_runtime education "$RUNTIME_PORT_EDUCATION" education "$GENIUS_URL" "$GENIUS_MODEL"
if curl -fsS "${FASTLANE_URL%/}/models" >/dev/null 2>&1; then
  sync_runtime corporate-fast "$RUNTIME_PORT_CORPORATE_FAST" corporate "$FASTLANE_URL" "$FASTLANE_MODEL"
  sync_runtime education-fast "$RUNTIME_PORT_EDUCATION_FAST" education "$FASTLANE_URL" "$FASTLANE_MODEL"
  RUNTIME_LABELS+=(corporate-fast education-fast)
  RUNTIME_PORTS+=("$RUNTIME_PORT_CORPORATE_FAST" "$RUNTIME_PORT_EDUCATION_FAST")
else
  log "fast lane unreachable — skipping corporate-fast/education-fast"
fi

log "starting gateways…"
mkdir -p "$RUNTIME_ROOT/logs"
for label in "${RUNTIME_LABELS[@]}"; do
  setsid nohup env -i "${SHINRAI_RUNTIME_CHILD_ENV[@]}" \
    bash "$RUN_API" "$RUNTIME_ROOT/$label" >>"$RUNTIME_ROOT/logs/${label}.log" 2>&1 </dev/null &
done

for index in "${!RUNTIME_LABELS[@]}"; do
  label="${RUNTIME_LABELS[$index]}"
  port="${RUNTIME_PORTS[$index]}"
  key_var="RUNTIME_KEY_$(printf '%s' "$label" | tr '[:lower:]-' '[:upper:]_')"
  key="${!key_var:-}"
  authenticated=0
  for _ in $(seq 1 60); do
    if shinrai_runtime_auth_probe "$port" "$key"; then
      authenticated=1
      break
    fi
    sleep 2
  done
  (( authenticated == 1 )) || die "$label :$port rejected its expected runtime key"
  log "OK $label :$port authenticated"
done

HOST_GW="${SHINRAI_DOCKER_HOST_GATEWAY:-172.17.0.1}"
if [[ "${SHINRAI_RUNTIME_BIND_HOST}" == "0.0.0.0" ]]; then
  for port in "${RUNTIME_PORTS[@]}"; do
    pkill -f "socat TCP-LISTEN:${port},bind=${HOST_GW}" 2>/dev/null || true
  done
  log "runtime bind-all — socat bridges on configured runtime ports not needed"
else
  ensure_bridge() {
    local port="$1"
    if ss -tlnp 2>/dev/null | grep -q "${HOST_GW}:${port} "; then return; fi
    if command -v socat >/dev/null; then
      setsid nohup socat "TCP-LISTEN:${port},bind=${HOST_GW},fork,reuseaddr" "TCP:127.0.0.1:${port}" >/dev/null 2>&1 &
      log "bridged ${HOST_GW}:${port} → 127.0.0.1:${port}"
    fi
  }
  for port in "${RUNTIME_PORTS[@]}"; do
    ensure_bridge "$port"
  done
fi

log "restarting core-be to pick up runtime keys + OAuth env…"
shinrai_core_compose "$ENV_FILE" "$REPO/deploy/product/docker-compose.yml" \
  up -d --force-recreate --no-deps core-be
sleep 4

if docker exec shinrai-core-be node -e \
  "const o=process.env; process.exit(o.GOOGLE_OAUTH_CLIENT_ID&&o.GOOGLE_OAUTH_CLIENT_SECRET&&o.GOOGLE_OAUTH_REDIRECT_URI?0:1)" \
  2>/dev/null; then
  log "Google OAuth env present in core-be"
else
  log "WARN: Google OAuth vars missing inside core-be — check $ENV_FILE and redeploy"
fi

log "done — runtimes and core-be resynced"
