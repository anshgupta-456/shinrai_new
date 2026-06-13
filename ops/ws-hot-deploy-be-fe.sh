#!/usr/bin/env bash
# Hot-deploy core-be + core-fe only (skip full compose when cloudflared env blocks).
set -euo pipefail
REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
ENV_FILE="${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}"
cd "$REPO"
# Do NOT `source` product.env before docker run — exported empty host vars override
# --env-file values (2026-06-13 deploy incident). Read secrets only via --env-file.

log() { printf '[ws-hot-deploy] %s\n' "$*"; }

log "building core-be…"
docker build -f deploy/product/Dockerfile.be -t shinrai-core-be:local .

log "building core-fe (no-cache)…"
docker build --no-cache -f deploy/product/Dockerfile.fe -t shinrai-core-fe:local .

log "recreating core-be…"
docker stop shinrai-core-be 2>/dev/null || true
docker rm shinrai-core-be 2>/dev/null || true
docker run -d --name shinrai-core-be \
  --network shinrai-net --network llm-stack-net \
  --network-alias core-be \
  --add-host host.docker.internal:host-gateway \
  -p 127.0.0.1:3001:3001 \
  -v shinrai-product_be-data:/data \
  --env-file "$ENV_FILE" \
  -e PORT=3001 \
  -e SHINRAI_DB_PATH=/data/shinrai.db \
  -e SHINRAI_BRAIN_URL=http://gbrain:8210 \
  -e SHINRAI_INGEST_URL=http://ingest:8209 \
  -e SHINRAI_GENIUS_URL=http://llm-genius:8080/v1 \
  -e SHINRAI_ASR_URL=http://asr:8211 \
  -e CORS_ORIGIN=https://shinrai.shristyverse.com \
  -e SHINRAI_SYNC_ENABLED=1 \
  -e SHINRAI_SYNC_INTERVAL_S=180 \
  -e SHINRAI_AGENT_RUNTIME_URL_CORPORATE=http://host.docker.internal:8801 \
  -e SHINRAI_AGENT_RUNTIME_URL_EDUCATION=http://host.docker.internal:8802 \
  --restart unless-stopped \
  shinrai-core-be:local

log "recreating core-fe…"
docker stop shinrai-core-fe 2>/dev/null || true
docker rm shinrai-core-fe 2>/dev/null || true
docker run -d --name shinrai-core-fe \
  --network shinrai-net --network-alias core-fe \
  -p 127.0.0.1:3137:3137 \
  -e CORE_API_PROXY_TARGET=http://core-be:3001 \
  -e SHINRAI_ALLOW_DEV_LOGIN=1 \
  -e NODE_ENV=production \
  -e PORT=3137 \
  -e HOSTNAME=0.0.0.0 \
  --env-file "$ENV_FILE" \
  --restart unless-stopped \
  shinrai-core-fe:local

sleep 5
curl -fsS http://127.0.0.1:3001/health && log "core-be healthy"
curl -fsS -o /dev/null -w "core-fe login HTTP %{http_code}\n" http://127.0.0.1:3137/login
log "DONE"
