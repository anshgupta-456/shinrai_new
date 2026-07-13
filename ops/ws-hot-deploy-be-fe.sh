#!/usr/bin/env bash
# Hot-deploy core-be + core-fe via compose (NEVER hand-roll docker run — missing
# RUNTIME_KEY_* / FASTLANE / OAuth env broke agent turns + email live 2026-06-17).
set -euo pipefail

SCRIPT_DIR="${BASH_SOURCE[0]%/*}"
[[ "$SCRIPT_DIR" != "${BASH_SOURCE[0]}" ]] || SCRIPT_DIR=.
# shellcheck source=ops/lib/ws-product-env.sh
source "$SCRIPT_DIR/lib/ws-product-env.sh"
shinrai_reexec_clean_launcher "${BASH_SOURCE[0]}" "$@"
SCRIPT_DIR="$(cd -P -- "$SCRIPT_DIR" && pwd -P)"

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
ENV_FILE="${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}"
COMPOSE_FILE="$REPO/deploy/product/docker-compose.yml"
cd "$REPO"

log() { printf '[ws-hot-deploy] %s\n' "$*"; }

[[ -f "$COMPOSE_FILE" ]] || { printf '[ws-hot-deploy] ERROR: missing %s\n' "$COMPOSE_FILE" >&2; exit 1; }

log "building core-be…"
shinrai_core_compose "$ENV_FILE" "$COMPOSE_FILE" build core-be

log "building core-fe (no-cache)…"
shinrai_core_compose "$ENV_FILE" "$COMPOSE_FILE" build --no-cache core-fe

log "recreating core-be + core-fe (compose — full env contract)…"
shinrai_core_compose "$ENV_FILE" "$COMPOSE_FILE" up -d --force-recreate core-be core-fe

sleep 5
curl -fsS http://127.0.0.1:3001/health && log "core-be healthy"
curl -fsS -o /dev/null -w "core-fe login HTTP %{http_code}\n" http://127.0.0.1:3137/login
log "DONE"
