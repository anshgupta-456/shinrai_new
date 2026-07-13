#!/usr/bin/env bash
# ws-runtime-restart.sh — restart BOTH hermes runtime gateways on the WS.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Encodes the two lessons that cost a live outage on 2026-06-12:
# - SHINRAI_HERMES_VENV must point at the WS venv (~/.shinrai/hermes-venv);
#   run-api-server.sh's in-tree default does not exist on the WS.
# - setsid + </dev/null is the ONLY detach that survives ssh+wsl session
#   teardown (plain nohup children die with the wsl relay).
# Run ON the WS:  bash ops/ws-runtime-restart.sh
set -euo pipefail

SCRIPT_DIR="${BASH_SOURCE[0]%/*}"
[[ "$SCRIPT_DIR" != "${BASH_SOURCE[0]}" ]] || SCRIPT_DIR=.
# shellcheck source=ops/lib/ws-product-env.sh
source "$SCRIPT_DIR/lib/ws-product-env.sh"
shinrai_reexec_clean_launcher "${BASH_SOURCE[0]}" "$@"
SCRIPT_DIR="$(cd -P -- "$SCRIPT_DIR" && pwd -P)"

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
ENV_FILE="${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}"
RUN_API="$REPO/projects/shinrai/agents/runtime/run-api-server.sh"
MK_HOME="$REPO/projects/shinrai/agents/runtime/mk-home.sh"
RUNTIME_ROOT="${SHINRAI_RUNTIME_ROOT:-$HOME/.shinrai/runtime}"
LOGS="$RUNTIME_ROOT/logs"
SHINRAI_HERMES_VENV="${SHINRAI_HERMES_VENV:-$HOME/.shinrai/hermes-venv}"

log() { printf '[runtime-restart] %s\n' "$*"; }
die() { printf '[runtime-restart] ERROR: %s\n' "$*" >&2; exit 1; }

shinrai_load_core_compose_contract "$ENV_FILE" || die "unsafe Core env/bootstrap contract rejected"

# Prefer the full resync (key sync + all four gateways + core-be) when available.
RESYNC="$REPO/ops/ws-runtime-resync.sh"
if [[ -x "$RESYNC" ]]; then
  shinrai_build_runtime_control_env \
    "$REPO" "$ENV_FILE" "$RUNTIME_ROOT" "$SHINRAI_HERMES_VENV" "${SHINRAI_RUNTIME_BIND_HOST:-}"
  exec env -i "${SHINRAI_RUNTIME_CONTROL_ENV[@]}" bash "$RESYNC"
fi

# Standalone fallback preserves the same key custody, stop, authentication, and
# Core recreation boundaries as resync; it exists only for older checkouts.
[[ -x "$MK_HOME" && -x "$RUN_API" ]] || die "runtime home/server launchers are missing"
RUNTIME_PORT_CORPORATE="${RUNTIME_PORT_CORPORATE:-8801}"
RUNTIME_PORT_EDUCATION="${RUNTIME_PORT_EDUCATION:-8802}"
RUNTIME_PORT_CORPORATE_FAST="${RUNTIME_PORT_CORPORATE_FAST:-8803}"
RUNTIME_PORT_EDUCATION_FAST="${RUNTIME_PORT_EDUCATION_FAST:-8804}"
AI_GATEWAY_URL="${SHINRAI_AI_BASE_URL:-}"
GENIUS_URL="${SHINRAI_GENIUS_URL:-${AI_GATEWAY_URL:-http://127.0.0.1:8003/v1}}"
FASTLANE_URL="${SHINRAI_FASTLANE_URL:-${AI_GATEWAY_URL:-http://127.0.0.1:8004/v1}}"
SEARXNG_URL="${SHINRAI_SEARXNG_URL:-${SEARXNG_URL:-http://127.0.0.1:8230}}"
SHINRAI_FASTLANE_URL="$FASTLANE_URL"
SHINRAI_GENIUS_MODEL="${SHINRAI_GENIUS_MODEL:-shinrai-genius}"
SHINRAI_FASTLANE_MODEL="${SHINRAI_FASTLANE_MODEL:-shinrai-fast}"
SHINRAI_RUNTIME_BIND_HOST="${SHINRAI_RUNTIME_BIND_HOST:-0.0.0.0}"
shinrai_build_runtime_child_env

log "stopping stale gateways"
shinrai_stop_runtime_gateways || die "could not prove stale runtimes stopped"
sleep 2

sync_runtime() {
  local label="${1:?label required}"
  local port="${2:?port required}"
  local product="${3:?product required}"
  local model_url="${4:?model URL required}"
  local model_name="${5:?model name required}"
  local home="$RUNTIME_ROOT/$label"
  local key_var key
  key_var="RUNTIME_KEY_$(printf '%s' "$label" | tr '[:lower:]-' '[:upper:]_')"
  key="${!key_var:-}"

  if [[ -z "$key" ]]; then
    key="$(env -i "${SHINRAI_RUNTIME_CHILD_ENV[@]}" \
      "SHINRAI_RUNTIME_BIND_HOST=$SHINRAI_RUNTIME_BIND_HOST" \
      "SHINRAI_CORE_INTERNAL_URL=${SHINRAI_CORE_INTERNAL_URL:-http://127.0.0.1:3001/internal/read}" \
      bash "$MK_HOME" "$home" "$product" "$model_url" "$port" "$model_name" \
      3<<<"" 4<<<"${SHINRAI_MOAT_SECRET:-}" 5<<<"${SHINRAI_RUNTIME_SERVICE_KEY:-}")"
    shinrai_upsert_env_value "$ENV_FILE" "$key_var" "$key" || die "failed to persist $key_var"
  else
    env -i "${SHINRAI_RUNTIME_CHILD_ENV[@]}" \
      "SHINRAI_RUNTIME_BIND_HOST=$SHINRAI_RUNTIME_BIND_HOST" \
      "SHINRAI_CORE_INTERNAL_URL=${SHINRAI_CORE_INTERNAL_URL:-http://127.0.0.1:3001/internal/read}" \
      bash "$MK_HOME" "$home" "$product" "$model_url" "$port" "$model_name" \
      3<<<"$key" 4<<<"${SHINRAI_MOAT_SECRET:-}" 5<<<"${SHINRAI_RUNTIME_SERVICE_KEY:-}" >/dev/null
  fi
  printf -v "$key_var" '%s' "$key"
  export -n "${key_var?}" 2>/dev/null || true
  rm -f "$home/gateway.pid" "$home/gateway.lock"
}

RUNTIME_LABELS=(corporate education)
RUNTIME_PORTS=("$RUNTIME_PORT_CORPORATE" "$RUNTIME_PORT_EDUCATION")
sync_runtime corporate "$RUNTIME_PORT_CORPORATE" corporate "$GENIUS_URL" "$SHINRAI_GENIUS_MODEL"
sync_runtime education "$RUNTIME_PORT_EDUCATION" education "$GENIUS_URL" "$SHINRAI_GENIUS_MODEL"
if curl -fsS "${FASTLANE_URL%/}/models" >/dev/null 2>&1; then
  sync_runtime corporate-fast "$RUNTIME_PORT_CORPORATE_FAST" corporate "$FASTLANE_URL" "$SHINRAI_FASTLANE_MODEL"
  sync_runtime education-fast "$RUNTIME_PORT_EDUCATION_FAST" education "$FASTLANE_URL" "$SHINRAI_FASTLANE_MODEL"
  RUNTIME_LABELS+=(corporate-fast education-fast)
  RUNTIME_PORTS+=("$RUNTIME_PORT_CORPORATE_FAST" "$RUNTIME_PORT_EDUCATION_FAST")
fi

mkdir -p "$LOGS"
for product in "${RUNTIME_LABELS[@]}"; do
  setsid nohup env -i "${SHINRAI_RUNTIME_CHILD_ENV[@]}" \
    bash "$RUN_API" "$RUNTIME_ROOT/$product" >> "$LOGS/$product.log" 2>&1 < /dev/null &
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
  log "$label :$port authenticated"
done

log "recreating core-be through the canonical contract"
shinrai_core_compose "$ENV_FILE" "$REPO/deploy/product/docker-compose.yml" \
  up -d --force-recreate --no-deps core-be
