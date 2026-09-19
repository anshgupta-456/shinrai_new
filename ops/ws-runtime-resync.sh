#!/usr/bin/env bash
# ws-runtime-resync.sh — kill stale gateways, resync API keys, restart runtimes + core-be.
# Fixes "Invalid API key" agent turns when root/dev gateways compete or keys drift.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
set -euo pipefail

# ── AUTH BOUNDARY: scrub ambient secrets BEFORE the first subprocess ─────────
# Added by b6db35cd "fix(auth): close second review boundaries" (2026-07-14) and
# mechanically LOST from all seven launchers by 25779662 "Restore missing files
# from feat/preset-ui-port" (2026-07-22) — the same restore K-029 records as
# having dropped the /factory rewrite. core-auth-boundary has been correctly RED
# ever since. Restored 2026-08-29 verbatim from 25779662^; do not inline-edit.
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
export SHINRAI_HERMES_VENV="${SHINRAI_HERMES_VENV:-$HOME/.shinrai/hermes-venv}"

log() { printf '[runtime-resync] %s\n' "$*"; }
die() { printf '[runtime-resync] ERROR: %s\n' "$*" >&2; exit 1; }

[[ -f "$ENV_FILE" ]] || { echo "missing $ENV_FILE" >&2; exit 1; }
[[ -x "$MK_HOME" ]] || { echo "missing $MK_HOME" >&2; exit 1; }

log "stopping all hermes gateways (root + dev stale procs)…"
if command -v sudo >/dev/null 2>&1; then
  sudo pkill -f "hermes_cli.main gateway" 2>/dev/null || true
else
  pkill -f "hermes_cli.main gateway" 2>/dev/null || true
fi
sleep 3

# Auto-export mode plus a plain source exported EVERY value in product.env into
# therefore into every child process it spawns. Load it as DATA instead:
# assignments are literal, the export bit is cleared, and the file's custody
# (0600, regular file, non-symlink, trusted parents), the operator contract,
# and all four runtime ports are validated before anything else runs.
# Restored from 25779662^ (auth boundary).
shinrai_load_core_compose_contract "$ENV_FILE" || die "unsafe Core env/bootstrap contract rejected"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/ws-product-env.sh
source "$SCRIPT_DIR/lib/ws-product-env.sh"
shinrai_runtime_resync_products || { echo "hermes product list rejected" >&2; exit 1; }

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
# Behavioural allowlist for the hermes child: only non-secret topology crosses,
# even if product credentials are exported in this shell. Restored with the FD
# secret handoff below (25779662^). NOTE the fast-lane value: $FASTLANE_URL is
# the B1 DECISION variable and is deliberately empty when the fast lane is
# collapsed into the genius, but the child-env builder requires a non-empty URL,
# so the child gets the same :8004 default the reviewed original used. Emptiness
# still decides whether fast homes are minted, further down.
SEARXNG_URL="${SHINRAI_SEARXNG_URL:-${SEARXNG_URL:-http://127.0.0.1:8230}}"
SHINRAI_FASTLANE_URL="${FASTLANE_URL:-http://127.0.0.1:8004/v1}"
SHINRAI_GENIUS_MODEL="$GENIUS_MODEL"
SHINRAI_FASTLANE_MODEL="$FASTLANE_MODEL"
shinrai_build_runtime_child_env
# Hermes OpenAI client Authorization for genius proxy (Spark token).
if [[ -n "${SHINRAI_SPARK_TOKEN:-}" ]]; then
  export OPENAI_API_KEY="${OPENAI_API_KEY:-$SHINRAI_SPARK_TOKEN}"
  export SHINRAI_GENIUS_API_KEY="${SHINRAI_GENIUS_API_KEY:-$SHINRAI_SPARK_TOKEN}"
fi
mkdir -p "$RUNTIME_ROOT/logs"
for _product in "${SHINRAI_RUNTIME_PRODUCTS[@]}"; do
  mkdir -p "$RUNTIME_ROOT/$_product"
  if [[ "$_product" != "factory" ]]; then
    mkdir -p "$RUNTIME_ROOT/${_product}-fast"
  fi
done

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

  # mk-home.sh has required EXACTLY 5 non-secret arguments with secrets on FDs
  # 3/4/5 since d5734852 (2026-07-14). 25779662 reverted the CALLERS to the old
  # 8-positional-argument form but left mk-home hardened, so every mint/sync
  # call here has died on `expected 5 nonsecret arguments` since 2026-07-22 —
  # this script could not create a single runtime home. Restored from the
  # reviewed original at 25779662^. Secrets travel on file descriptors, never in
  # argv (visible in `ps`) and never in the child environment.
  if [[ -z "$key" ]]; then
    key="$(env -i "${SHINRAI_RUNTIME_CHILD_ENV[@]}" \
      "SHINRAI_RUNTIME_BIND_HOST=${SHINRAI_RUNTIME_BIND_HOST:-0.0.0.0}" \
      "SHINRAI_CORE_INTERNAL_URL=${SHINRAI_CORE_INTERNAL_URL:-http://127.0.0.1:3001/internal/read}" \
      bash "$MK_HOME" "$home" "$product" "$model_url" "$port" "$model_name" \
      3<<<"" 4<<<"${SHINRAI_MOAT_SECRET:-}" 5<<<"${SHINRAI_RUNTIME_SERVICE_KEY:-}")"
    # Atomic 0600 upsert instead of `sed -i` — the old form put the freshly
    # minted key into a child process argv.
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
  # Hand the key back so the per-tenant loop can write the resolver pair without
  # re-reading the env file mid-run.
  SHINRAI_SYNCED_RUNTIME_KEY="$key"
}

for _product in "${SHINRAI_RUNTIME_PRODUCTS[@]}"; do
  sync_runtime "$_product" "$(shinrai_runtime_port_for "$_product")" "$_product" "$GENIUS_URL" "$GENIUS_MODEL"
done

# ── Per-tenant hermes homes (education-improvement-plan §5.1 / P9·6.4) ────────
# One HERMES_HOME per tenant×product, so a school's learned rubric, episodic
# memory, and SessionDB cannot surface in another school's turn. Unconfigured
# (no SHINRAI_RUNTIME_TENANTS) mints nothing and changes nothing.
TENANT_COMPOSE_OVERRIDE="$RUNTIME_ROOT/docker-compose.tenant-runtimes.yml"
TENANT_ENV_PAIRS=()
TENANT_RUNTIME_LABELS=()
shinrai_runtime_tenants || { echo "tenant list rejected" >&2; exit 1; }
if (( ${#SHINRAI_RUNTIME_TENANT_LIST[@]} > 0 )); then
  _tenant_index=0
  for _tenant in "${SHINRAI_RUNTIME_TENANT_LIST[@]}"; do
    for _product in "${SHINRAI_RUNTIME_PRODUCTS[@]}"; do
      _slug="$(shinrai_tenant_env_slug "$_tenant")"
      _label="$(shinrai_tenant_runtime_label "$_product" "$_tenant")"
      _tport="$(shinrai_tenant_runtime_port "$_tenant_index")" \
        || { echo "tenant runtime port rejected" >&2; exit 1; }
      mkdir -p "$RUNTIME_ROOT/$_label"
      sync_runtime "$_label" "$_tport" "$_product" "$GENIUS_URL" "$GENIUS_MODEL"
      _suffix="$(printf '%s' "$_product" | tr '[:lower:]' '[:upper:]')"
      # BOTH halves are required by the resolver; writing only one leaves the
      # tenant silently on the shared home, which is the failure this closes.
      TENANT_ENV_PAIRS+=(
        "SHINRAI_AGENT_RUNTIME_URL_${_suffix}__T_${_slug}=http://host.docker.internal:${_tport}"
        "SHINRAI_AGENT_RUNTIME_KEY_${_suffix}__T_${_slug}=${SHINRAI_SYNCED_RUNTIME_KEY}"
      )
      TENANT_RUNTIME_LABELS+=("$_label")
      log "tenant home ${_label} :${_tport} → ${_suffix}__T_${_slug}"
      _tenant_index=$(( _tenant_index + 1 ))
    done
  done
  shinrai_render_tenant_runtime_compose "$TENANT_COMPOSE_OVERRIDE" TENANT_ENV_PAIRS
  log "rendered ${#TENANT_ENV_PAIRS[@]} tenant env pair(s) → $TENANT_COMPOSE_OVERRIDE"
else
  rm -f "$TENANT_COMPOSE_OVERRIDE"
  log "no SHINRAI_RUNTIME_TENANTS — shared per-product homes only"
fi
if [[ -n "$FASTLANE_URL" ]] && curl -fsS "${FASTLANE_URL%/}/models" >/dev/null 2>&1; then
  for _product in "${SHINRAI_RUNTIME_PRODUCTS[@]}"; do
    [[ "$_product" == "factory" ]] && continue
    sync_runtime "${_product}-fast" "$(shinrai_runtime_port_for "${_product}-fast")" "$_product" "$FASTLANE_URL" "$FASTLANE_MODEL"
  done
else
  log "fast-lane skipped (unset or unreachable) — B1 collapse to genius @ ${GENIUS_URL}"
fi

log "starting gateways…"
start_gateway() {
  local label="$1"
  [[ -f "$RUNTIME_ROOT/$label/.env" ]] || return 0
  # The gateway inherits the SAME behavioural allowlist as every other hermes
  # child: only non-secret topology crosses. The ad-hoc per-variable env form
  # passed this shell's whole environment through (product credentials
  # included) and set one variable on top. SHINRAI_HERMES_VENV is already IN
  # the allowlist, so nothing is lost. Restored from 25779662^.
  setsid nohup env -i "${SHINRAI_RUNTIME_CHILD_ENV[@]}" \
    bash "$RUN_API" "$RUNTIME_ROOT/$label" >>"$RUNTIME_ROOT/logs/${label}.log" 2>&1 </dev/null &
}
for _product in "${SHINRAI_RUNTIME_PRODUCTS[@]}"; do
  start_gateway "$_product"
  start_gateway "${_product}-fast"
done
# Tenant homes are gateways too — minting one without starting it leaves Core
# resolving to a dead port for that tenant only, which looks like "the agent is
# down for one school" and nothing else.
for _label in ${TENANT_RUNTIME_LABELS[@]+"${TENANT_RUNTIME_LABELS[@]}"}; do
  start_gateway "$_label"
done
sleep 12

# Re-read after minting: the file now carries the new RUNTIME_KEY_* values.
# Still loaded as data, still validated, still not exported.
shinrai_load_core_compose_contract "$ENV_FILE" || die "unsafe Core env/bootstrap contract rejected"

verify_auth() {
  local label="$1"
  local port="$2"
  local key="$3"
  # Previously built the bearer header inline as a curl argument, putting the
  # runtime key in a child process argv where any local user could read it via
  # `ps`. It also POSTed /v1/runs, so every health check CREATED a run.
  # shinrai_runtime_auth_probe passes the header on stdin (--header @-) against
  # side-effect-free /v1/models instead.
  if shinrai_runtime_auth_probe "$port" "$key"; then
    log "OK $label :$port auth"
  else
    log "FAIL $label :$port auth"
    return 1
  fi
}

for _product in "${SHINRAI_RUNTIME_PRODUCTS[@]}"; do
  _key_var="RUNTIME_KEY_$(printf '%s' "$_product" | tr '[:lower:]' '[:upper:]')"
  eval "_key=\${${_key_var}:-}"
  verify_auth "$_product" "$(shinrai_runtime_port_for "$_product")" "$_key"
done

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
  for _product in "${SHINRAI_RUNTIME_PRODUCTS[@]}"; do
    ensure_bridge "$(shinrai_runtime_port_for "$_product")"
    if [[ "$_product" != "factory" ]]; then
      ensure_bridge "$(shinrai_runtime_port_for "${_product}-fast")"
    fi
  done
fi

log "restarting core-be to pick up runtime keys + OAuth env…"
# Through the canonical helper, not a bare `docker compose`: it re-validates the
# env/bootstrap custody immediately before execution and starts Compose from an
# empty environment with only the protected env-file path supplying credentials.
CORE_COMPOSE_EXTRA=()
if [[ -f "$TENANT_COMPOSE_OVERRIDE" ]]; then
  CORE_COMPOSE_EXTRA+=(-f "$TENANT_COMPOSE_OVERRIDE")
  log "including per-tenant runtime override"
fi
shinrai_core_compose "$ENV_FILE" "$REPO/deploy/product/docker-compose.yml" \
  ${CORE_COMPOSE_EXTRA[@]+"${CORE_COMPOSE_EXTRA[@]}"} up -d --force-recreate core-be
sleep 4

if docker exec shinrai-core-be node -e \
  "const o=process.env; process.exit(o.GOOGLE_OAUTH_CLIENT_ID&&o.GOOGLE_OAUTH_CLIENT_SECRET&&o.GOOGLE_OAUTH_REDIRECT_URI?0:1)" \
  2>/dev/null; then
  log "Google OAuth env present in core-be"
else
  log "WARN: Google OAuth vars missing inside core-be — check $ENV_FILE and redeploy"
fi

if (( ${#SHINRAI_RUNTIME_PRODUCTS[@]} > 0 )); then
  _first="${SHINRAI_RUNTIME_PRODUCTS[0]}"
  _key_var="RUNTIME_KEY_$(printf '%s' "$_first" | tr '[:lower:]' '[:upper:]')"
  eval "_key=\${${_key_var}:-}"
  log "done — ${_first} runtime key prefix: ${_key:0:16}…"
else
  log "done — no licensed hermes homes"
fi
