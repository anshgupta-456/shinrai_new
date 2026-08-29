#!/usr/bin/env bash
# Hot-deploy core-be + core-fe via compose (NEVER hand-roll docker run — missing
# RUNTIME_KEY_* / FASTLANE / OAuth env broke agent turns + email live 2026-06-17).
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
REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
ENV_FILE="${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}"
cd "$REPO"

log() { printf '[ws-hot-deploy] %s\n' "$*"; }

log "building core-be…"
# Through the canonical helper: it re-validates env/bootstrap custody right
# before exec and starts Compose from an empty environment (auth boundary).
shinrai_core_compose "$ENV_FILE" "$REPO/deploy/product/docker-compose.yml" build core-be

log "building core-fe (no-cache)…"
shinrai_core_compose "$ENV_FILE" "$REPO/deploy/product/docker-compose.yml" build --no-cache core-fe

log "recreating core-be + core-fe (compose — full env contract)…"
shinrai_core_compose "$ENV_FILE" "$REPO/deploy/product/docker-compose.yml" up -d --force-recreate core-be core-fe

sleep 5
curl -fsS http://127.0.0.1:3001/health && log "core-be healthy"
curl -fsS -o /dev/null -w "core-fe login HTTP %{http_code}\n" http://127.0.0.1:3137/login
log "DONE"
