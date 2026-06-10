#!/usr/bin/env bash
# ws-product-deploy.sh — pull latest SHINRAI-WS, boot hermes runtimes, deploy product stack.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Run ON the WS (WSL user dev):
#   bash /mnt/d/projects/shinrai-ws/ops/ws-product-deploy.sh
#
# Idempotent: safe to re-run after code updates.
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/mnt/d/projects/shinrai-ws}"
ENV_FILE="$REPO/deploy/product/.env"
RUNTIME_ROOT="${SHINRAI_RUNTIME_ROOT:-/mnt/d/secrets/shinrai-runtime}"
GENIUS_URL="${SHINRAI_GENIUS_URL:-http://127.0.0.1:8003/v1}"
LOG_DIR="$RUNTIME_ROOT/logs"

log() { printf '[ws-product-deploy] %s\n' "$*"; }
die() { printf '[ws-product-deploy] ERROR: %s\n' "$*" >&2; exit 1; }

cd "$REPO"
log "repo=$REPO"

if ! command -v docker >/dev/null; then die "docker missing — run ws-bootstrap.sh first"; fi
campus-doctor.sh >/dev/null || die "campus-doctor failed — fix infra before product deploy"

log "git pull (Forgejo origin)…"
if [[ "${SHINRAI_SKIP_GIT_PULL:-}" != "1" ]]; then
  git pull --ff-only origin main
else
  log "SHINRAI_SKIP_GIT_PULL=1 — skipping git pull"
fi

# ── deploy secrets (.env) ───────────────────────────────────────────────────
mkdir -p "$(dirname "$ENV_FILE")"
if [[ ! -f "$ENV_FILE" ]]; then
  cp "$REPO/deploy/product/.env.example" "$ENV_FILE"
fi
# shellcheck disable=SC1090
source "$ENV_FILE"

gen_hex() { openssl rand -hex 32; }

if [[ "${SUPABASE_JWT_SECRET:-}" == change-me-jwt-secret-min-32-chars ]] || [[ -z "${SUPABASE_JWT_SECRET:-}" ]]; then
  SUPABASE_JWT_SECRET="$(gen_hex)"
  sed -i "s|^SUPABASE_JWT_SECRET=.*|SUPABASE_JWT_SECRET=${SUPABASE_JWT_SECRET}|" "$ENV_FILE"
  log "generated SUPABASE_JWT_SECRET"
fi
if [[ "${SHINRAI_MOAT_SECRET:-}" == change-me-moat-secret-32bytes-minimum!! ]] || [[ -z "${SHINRAI_MOAT_SECRET:-}" ]]; then
  SHINRAI_MOAT_SECRET="$(gen_hex)"
  sed -i "s|^SHINRAI_MOAT_SECRET=.*|SHINRAI_MOAT_SECRET=${SHINRAI_MOAT_SECRET}|" "$ENV_FILE"
  log "generated SHINRAI_MOAT_SECRET"
fi

RUNTIME_PORT_CORPORATE="${RUNTIME_PORT_CORPORATE:-8801}"
RUNTIME_PORT_EDUCATION="${RUNTIME_PORT_EDUCATION:-8802}"

# ── hermes venv bootstrap ───────────────────────────────────────────────────
HERMES_DIR="$REPO/projects/shinrai/agents/hermes"
if [[ ! -x "$HERMES_DIR/.venv/bin/python" ]]; then
  log "bootstrapping hermes venv (first run — may take several minutes)…"
  if ! command -v uv >/dev/null; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
  fi
  export PATH="$HOME/.local/bin:$PATH"
  cd "$HERMES_DIR"
  uv venv
  uv sync
  cd "$REPO"
fi

# ── hermes runtime homes + api_server processes ─────────────────────────────
mkdir -p "$RUNTIME_ROOT"/{corporate,education} "$LOG_DIR"
MK_HOME="$REPO/projects/shinrai/agents/runtime/mk-home.sh"
RUN_API="$REPO/projects/shinrai/agents/runtime/run-api-server.sh"

start_runtime() {
  local product="$1" port="$2" home="$RUNTIME_ROOT/$product"
  local key_var="RUNTIME_KEY_${product^^}"
  local key="${!key_var:-}"

  if [[ -z "$key" ]]; then
    key="$(bash "$MK_HOME" "$home" "$product" "$GENIUS_URL" "$port" "" "$SHINRAI_MOAT_SECRET")"
    if grep -q "^${key_var}=" "$ENV_FILE"; then
      sed -i "s|^${key_var}=.*|${key_var}=${key}|" "$ENV_FILE"
    else
      echo "${key_var}=${key}" >> "$ENV_FILE"
    fi
    log "minted runtime key for $product → $key_var"
  else
    bash "$MK_HOME" "$home" "$product" "$GENIUS_URL" "$port" "$key" "$SHINRAI_MOAT_SECRET" >/dev/null
  fi

  if curl -fsS "http://127.0.0.1:${port}/health" >/dev/null 2>&1; then
    log "runtime $product already healthy on :$port"
    return
  fi

  log "starting hermes api_server ($product) on :$port…"
  nohup bash "$RUN_API" "$home" >>"$LOG_DIR/${product}.log" 2>&1 &
  echo $! > "$RUNTIME_ROOT/${product}.pid"
  for _ in $(seq 1 60); do
    if curl -fsS "http://127.0.0.1:${port}/health" >/dev/null 2>&1; then
      log "runtime $product healthy"
      return
    fi
    sleep 2
  done
  die "runtime $product failed to become healthy — see $LOG_DIR/${product}.log"
}

# shellcheck disable=SC1090
source "$ENV_FILE"
start_runtime corporate "$RUNTIME_PORT_CORPORATE"
start_runtime education "$RUNTIME_PORT_EDUCATION"

# ── docker product stack ────────────────────────────────────────────────────
log "building + starting product compose (gbrain, core-be, core-fe)…"
docker compose --env-file "$ENV_FILE" -f "$REPO/deploy/product/docker-compose.yml" build
docker compose --env-file "$ENV_FILE" -f "$REPO/deploy/product/docker-compose.yml" up -d

# ── ingest sidecar (refresh if compose present) ─────────────────────────────
if [[ -f "$REPO/projects/shinrai/ingest/docker-compose.yml" ]]; then
  log "ensuring ingest sidecar is up…"
  docker compose -f "$REPO/projects/shinrai/ingest/docker-compose.yml" up -d --build
fi

log "running product smoke…"
bash "$REPO/ops/ws-product-smoke.sh"

log "DONE — product stack live on loopback:"
log "  FE  http://127.0.0.1:3137"
log "  BE  http://127.0.0.1:3001/health"
log "  Brain http://127.0.0.1:8210/health"
log "  Ingest http://127.0.0.1:8209/health"
log "Mac: ssh -L 3137:127.0.0.1:3137 shristyverse-win (then open http://127.0.0.1:3137/login)"
