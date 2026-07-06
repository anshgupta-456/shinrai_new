#!/usr/bin/env bash
set -euo pipefail
REPO="${SHINRAI_WS_ROOT:-$HOME/projects/shinrai-ws}"
ENV_FILE="${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}"
MK_HOME="$REPO/projects/shinrai/agents/runtime/mk-home.sh"
RUNTIME_ROOT="${SHINRAI_RUNTIME_ROOT:-$HOME/.shinrai/runtime}"
export SHINRAI_RUNTIME_BIND_HOST=0.0.0.0

set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

pkill -f 'socat TCP-LISTEN:880[1-5],bind=172.17.0.1' 2>/dev/null || true

for spec in "corporate:8801:corporate" "education:8802:education" "factory:8805:factory"; do
  IFS=: read -r label port product <<<"$spec"
  key_var="RUNTIME_KEY_${label^^}"
  eval "key=\${${key_var}}"
  SHINRAI_RUNTIME_BIND_HOST=0.0.0.0 bash "$MK_HOME" \
    "$RUNTIME_ROOT/$label" "$product" "${SHINRAI_GENIUS_URL:-http://127.0.0.1:8003/v1}" \
    "$port" "$key" "${SHINRAI_MOAT_SECRET:-}" "${SHINRAI_RUNTIME_SERVICE_KEY:-}" \
    "${SHINRAI_GENIUS_MODEL:-shinrai-genius}" >/dev/null
  echo "$label $(grep API_SERVER_HOST "$RUNTIME_ROOT/$label/.env")"
done

SHINRAI_WS_ROOT="$REPO" SHINRAI_RUNTIME_BIND_HOST=0.0.0.0 bash "$REPO/ops/ws-runtime-resync.sh"
