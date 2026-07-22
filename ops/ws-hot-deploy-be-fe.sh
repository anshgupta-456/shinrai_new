#!/usr/bin/env bash
# Hot-deploy core-be + core-fe via compose (NEVER hand-roll docker run — missing
# RUNTIME_KEY_* / FASTLANE / OAuth env broke agent turns + email live 2026-06-17).
set -euo pipefail
REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
ENV_FILE="${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}"
cd "$REPO"

log() { printf '[ws-hot-deploy] %s\n' "$*"; }

log "building core-be…"
docker compose --env-file "$ENV_FILE" -f "$REPO/deploy/product/docker-compose.yml" build core-be

log "building core-fe (no-cache)…"
docker compose --env-file "$ENV_FILE" -f "$REPO/deploy/product/docker-compose.yml" build --no-cache core-fe

log "recreating core-be + core-fe (compose — full env contract)…"
docker compose --env-file "$ENV_FILE" -f "$REPO/deploy/product/docker-compose.yml" up -d --force-recreate core-be core-fe

sleep 5
curl -fsS http://127.0.0.1:3001/health && log "core-be healthy"
curl -fsS -o /dev/null -w "core-fe login HTTP %{http_code}\n" http://127.0.0.1:3137/login
log "DONE"
