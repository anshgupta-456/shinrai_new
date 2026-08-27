#!/usr/bin/env bash
# ws-runtime-bind-all-fix.sh — remint licensed hermes homes on 0.0.0.0, then resync.
# Education-only / factory-only pins skip unused SKUs (same list as ws-runtime-resync.sh).
set -euo pipefail
REPO="${SHINRAI_WS_ROOT:-$HOME/projects/shinrai-ws}"
ENV_FILE="${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}"
MK_HOME="$REPO/projects/shinrai/agents/runtime/mk-home.sh"
RUNTIME_ROOT="${SHINRAI_RUNTIME_ROOT:-$HOME/.shinrai/runtime}"
export SHINRAI_RUNTIME_BIND_HOST=0.0.0.0

[[ -f "$ENV_FILE" ]] || { echo "missing $ENV_FILE" >&2; exit 1; }
[[ -x "$MK_HOME" ]] || { echo "missing $MK_HOME" >&2; exit 1; }

set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/ws-product-env.sh
source "$SCRIPT_DIR/lib/ws-product-env.sh"
shinrai_runtime_resync_products || { echo "hermes product list rejected" >&2; exit 1; }

pkill -f 'socat TCP-LISTEN:880[1-5],bind=172.17.0.1' 2>/dev/null || true

for product in "${SHINRAI_RUNTIME_PRODUCTS[@]}"; do
  port="$(shinrai_runtime_port_for "$product")"
  key_var="RUNTIME_KEY_$(printf '%s' "$product" | tr '[:lower:]-' '[:upper:]_')"
  eval "key=\${${key_var}:-}"
  [[ -n "$key" ]] || { echo "missing ${key_var} for licensed home ${product}" >&2; exit 1; }
  SHINRAI_RUNTIME_BIND_HOST=0.0.0.0 bash "$MK_HOME" \
    "$RUNTIME_ROOT/$product" "$product" "${SHINRAI_GENIUS_URL:-http://127.0.0.1:8003/v1}" \
    "$port" "$key" "${SHINRAI_MOAT_SECRET:-}" "${SHINRAI_RUNTIME_SERVICE_KEY:-}" \
    "${SHINRAI_GENIUS_MODEL:-shinrai-genius}" >/dev/null
  echo "$product $(grep API_SERVER_HOST "$RUNTIME_ROOT/$product/.env")"
done

SHINRAI_WS_ROOT="$REPO" SHINRAI_RUNTIME_BIND_HOST=0.0.0.0 bash "$REPO/ops/ws-runtime-resync.sh"
