#!/usr/bin/env bash
# ws-runtime-resync.sh — kill stale gateways, resync API keys, restart runtimes + core-be.
# Fixes "Invalid API key" agent turns when root/dev gateways compete or keys drift.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-$HOME/projects/shinrai-ws}"
ENV_FILE="${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}"
RUNTIME_ROOT="${SHINRAI_RUNTIME_ROOT:-$HOME/.shinrai/runtime}"
MK_HOME="$REPO/projects/shinrai/agents/runtime/mk-home.sh"
RUN_API="$REPO/projects/shinrai/agents/runtime/run-api-server.sh"
export SHINRAI_HERMES_VENV="${SHINRAI_HERMES_VENV:-$HOME/.shinrai/hermes-venv}"

log() { printf '[runtime-resync] %s\n' "$*"; }

[[ -f "$ENV_FILE" ]] || { echo "missing $ENV_FILE" >&2; exit 1; }
[[ -x "$MK_HOME" ]] || { echo "missing $MK_HOME" >&2; exit 1; }

log "stopping all hermes gateways (root + dev stale procs)…"
if command -v sudo >/dev/null 2>&1; then
  sudo pkill -f "hermes_cli.main gateway" 2>/dev/null || true
else
  pkill -f "hermes_cli.main gateway" 2>/dev/null || true
fi
sleep 3

set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

AI_GATEWAY_URL="${SHINRAI_AI_BASE_URL:-}"
# Spark/H200 cutover: prefer SHINRAI_GENIUS_URL (:8910 proxy). Legacy WS default :8003.
if [[ -z "${SHINRAI_GENIUS_URL:-}" && -n "${SHINRAI_SPARK_URL:-}" ]]; then
  # Derive OpenAI proxy host from Spark URL (same host, port 8910).
  _spark_host="$(printf '%s' "$SHINRAI_SPARK_URL" | sed -E 's|^https?://([^/:]+).*|\1|')"
  SHINRAI_GENIUS_URL="http://${_spark_host:-127.0.0.1}:${H200_GENIUS_PROXY_PORT:-8910}/v1"
fi
GENIUS_URL="${SHINRAI_GENIUS_URL:-${AI_GATEWAY_URL:-http://127.0.0.1:8003/v1}}"
# Fast-lane: only when explicitly set AND reachable. Cutover collapses to genius (B1).
FASTLANE_URL="${SHINRAI_FASTLANE_URL:-}"
GENIUS_MODEL="${SHINRAI_GENIUS_MODEL:-shinrai-genius}"
FASTLANE_MODEL="${SHINRAI_FASTLANE_MODEL:-shinrai-fast}"
export SHINRAI_RUNTIME_BIND_HOST="${SHINRAI_RUNTIME_BIND_HOST:-0.0.0.0}"
# Hermes OpenAI client Authorization for genius proxy (Spark token).
if [[ -n "${SHINRAI_SPARK_TOKEN:-}" ]]; then
  export OPENAI_API_KEY="${OPENAI_API_KEY:-$SHINRAI_SPARK_TOKEN}"
  export SHINRAI_GENIUS_API_KEY="${SHINRAI_GENIUS_API_KEY:-$SHINRAI_SPARK_TOKEN}"
fi
mkdir -p "$RUNTIME_ROOT"/{corporate,education,corporate-fast,education-fast,factory} "$RUNTIME_ROOT/logs"

sync_runtime() {
  local label="$1"
  local port="$2"
  local product="$3"
  local model_url="$4"
  local model_name="$5"
  local home="$RUNTIME_ROOT/$label"
  local key_var="RUNTIME_KEY_$(printf '%s' "$label" | tr '[:lower:]-' '[:upper:]_')"
  local key
  eval "key=\${${key_var}:-}"

  if [[ -z "$key" ]]; then
    key="$(SHINRAI_RUNTIME_BIND_HOST="${SHINRAI_RUNTIME_BIND_HOST:-0.0.0.0}" bash "$MK_HOME" "$home" "$product" "$model_url" "$port" "" "${SHINRAI_MOAT_SECRET:-}" "${SHINRAI_RUNTIME_SERVICE_KEY:-}" "$model_name")"
    if grep -q "^${key_var}=" "$ENV_FILE"; then
      sed -i "s|^${key_var}=.*|${key_var}=${key}|" "$ENV_FILE"
    else
      echo "${key_var}=${key}" >> "$ENV_FILE"
    fi
    log "minted ${key_var}"
  else
    SHINRAI_RUNTIME_BIND_HOST="${SHINRAI_RUNTIME_BIND_HOST:-0.0.0.0}" bash "$MK_HOME" "$home" "$product" "$model_url" "$port" "$key" "${SHINRAI_MOAT_SECRET:-}" "${SHINRAI_RUNTIME_SERVICE_KEY:-}" "$model_name" >/dev/null
    log "synced ${key_var} → home .env"
  fi
  rm -f "$home/gateway.pid" "$home/gateway.lock"
}

sync_runtime corporate 8801 corporate "$GENIUS_URL" "$GENIUS_MODEL"
sync_runtime education 8802 education "$GENIUS_URL" "$GENIUS_MODEL"
sync_runtime factory 8805 factory "$GENIUS_URL" "$GENIUS_MODEL"
if [[ -n "$FASTLANE_URL" ]] && curl -fsS "${FASTLANE_URL%/}/models" >/dev/null 2>&1; then
  sync_runtime corporate-fast 8803 corporate "$FASTLANE_URL" "$FASTLANE_MODEL"
  sync_runtime education-fast 8804 education "$FASTLANE_URL" "$FASTLANE_MODEL"
else
  log "fast-lane skipped (unset or unreachable) — B1 collapse to genius @ ${GENIUS_URL}"
fi

log "starting gateways…"
for label in corporate education factory corporate-fast education-fast; do
  [[ -f "$RUNTIME_ROOT/$label/.env" ]] || continue
  setsid nohup env SHINRAI_HERMES_VENV="$SHINRAI_HERMES_VENV" \
    bash "$RUN_API" "$RUNTIME_ROOT/$label" >>"$RUNTIME_ROOT/logs/${label}.log" 2>&1 </dev/null &
done
sleep 12

set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

verify_auth() {
  local label="$1"
  local port="$2"
  local key="$3"
  local code
  code="$(curl -s -m 8 -o /dev/null -w '%{http_code}' \
    -H "Authorization: Bearer $key" \
    -H "Content-Type: application/json" \
    -d '{"input":"ping"}' \
    "http://127.0.0.1:${port}/v1/runs")"
  if [[ "$code" == "202" ]]; then
    log "OK $label :$port auth → HTTP $code"
  else
    log "FAIL $label :$port auth → HTTP $code"
    return 1
  fi
}

verify_auth corporate 8801 "$RUNTIME_KEY_CORPORATE"
verify_auth education 8802 "$RUNTIME_KEY_EDUCATION"
verify_auth factory 8805 "$RUNTIME_KEY_FACTORY"

HOST_GW="${SHINRAI_DOCKER_HOST_GATEWAY:-172.17.0.1}"
if [[ "${SHINRAI_RUNTIME_BIND_HOST}" == "0.0.0.0" ]]; then
  pkill -f 'socat TCP-LISTEN:880[1-5],bind=172.17.0.1' 2>/dev/null || true
  log "runtime bind-all — socat bridges on 8801-8805 not needed"
else
  ensure_bridge() {
    local port="$1"
    if ss -tlnp 2>/dev/null | grep -q "${HOST_GW}:${port} "; then return; fi
    if command -v socat >/dev/null; then
      setsid nohup socat "TCP-LISTEN:${port},bind=${HOST_GW},fork,reuseaddr" "TCP:127.0.0.1:${port}" >/dev/null 2>&1 &
      log "bridged ${HOST_GW}:${port} → 127.0.0.1:${port}"
    fi
  }
  ensure_bridge 8801
  ensure_bridge 8802
  ensure_bridge 8803
  ensure_bridge 8804
  ensure_bridge 8805
fi

log "restarting core-be to pick up runtime keys + OAuth env…"
docker compose --env-file "$ENV_FILE" -f "$REPO/deploy/product/docker-compose.yml" up -d --force-recreate core-be
sleep 4

if docker exec shinrai-core-be node -e \
  "const o=process.env; process.exit(o.GOOGLE_OAUTH_CLIENT_ID&&o.GOOGLE_OAUTH_CLIENT_SECRET&&o.GOOGLE_OAUTH_REDIRECT_URI?0:1)" \
  2>/dev/null; then
  log "Google OAuth env present in core-be"
else
  log "WARN: Google OAuth vars missing inside core-be — check $ENV_FILE and redeploy"
fi

log "done — corporate runtime key prefix: ${RUNTIME_KEY_CORPORATE:0:16}…"
