#!/usr/bin/env bash
# Fix core-be env (Google OAuth + secrets) without full rebuild.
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
ENV_FILE="${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}"
set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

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
  -e SHINRAI_AGENT_RUNTIME_KEY_CORPORATE="${RUNTIME_KEY_CORPORATE}" \
  -e SHINRAI_AGENT_RUNTIME_URL_EDUCATION=http://host.docker.internal:8802 \
  -e SHINRAI_AGENT_RUNTIME_KEY_EDUCATION="${RUNTIME_KEY_EDUCATION}" \
  --restart unless-stopped \
  shinrai-core-be:local

sleep 3
docker logs shinrai-core-be 2>&1 | head -6
docker inspect shinrai-core-be --format '{{index (index .Config.Env 0) 0}}' 2>/dev/null || true
grep -q GOOGLE_OAUTH_CLIENT_ID=5646 <(docker inspect shinrai-core-be --format '{{range .Config.Env}}{{println .}}{{end}}') && echo GOOGLE_OK || echo GOOGLE_MISSING
