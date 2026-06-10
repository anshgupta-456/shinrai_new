#!/usr/bin/env bash
# mk-home.sh — instantiate a SHINRAI hermes runtime home for ONE (tenant, product).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# One HERMES_HOME per tenant×product (memory/skills/state.db/cron are process-global
# in hermes — sharing a home across products would violate Edu⟂Corp by construction).
#
# Usage:
#   bash mk-home.sh <home-dir> <product> <genius-base-url> <api-port> [api-key]
#   bash mk-home.sh /tmp/shinrai-homes/dev-corporate corporate http://127.0.0.1:8003/v1 8801
#
# Writes: config.yaml (from home-template, endpoint substituted), SOUL.md (the
# bilingual 信頼 identity), .env (API_SERVER_* — loopback bind + required key).
# Prints the API key on stdout (the caller wires it into the Core BE env).
set -euo pipefail

HOME_DIR="${1:?home dir}"
PRODUCT="${2:?product (corporate|education)}"
GENIUS_URL="${3:?genius base url, e.g. http://llm-genius:8080/v1}"
API_PORT="${4:?api server port}"
API_KEY="${5:-$(openssl rand -hex 32)}"

case "$PRODUCT" in corporate|education) ;; *) echo "invalid product: $PRODUCT" >&2; exit 1;; esac

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SHINRAI_DIR="$(dirname "$HERE")/shinrai"

mkdir -p "$HOME_DIR"
sed "s|__GENIUS_BASE_URL__|${GENIUS_URL}|" "$HERE/home-template/config.yaml" > "$HOME_DIR/config.yaml"
cp "$SHINRAI_DIR/soul/SOUL.md" "$HOME_DIR/SOUL.md"

# .env is loaded into the process env by hermes (override=true). Loopback bind:
# the runtime is reachable ONLY by the Core BE on the same host/compose net.
cat > "$HOME_DIR/.env" <<EOF
API_SERVER_ENABLED=true
API_SERVER_HOST=127.0.0.1
API_SERVER_PORT=${API_PORT}
API_SERVER_KEY=${API_KEY}
SHINRAI_PRODUCT=${PRODUCT}
EOF
chmod 600 "$HOME_DIR/.env"

echo "$API_KEY"
