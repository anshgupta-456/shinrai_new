#!/usr/bin/env bash
# ws-genius-product-verify.sh — prove licensed hermes homes can reach WS genius :8003.
# Probes SHINRAI_PRODUCTS / SHINRAI_ALLOWED_PRODUCTS (workstation default: all three).
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
ENV_FILE="${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}"
GENIUS="${SHINRAI_GENIUS_PROBE_URL:-http://127.0.0.1:8003/v1/models}"
FAIL=0

check() {
  local label="$1" url="$2"
  if curl -sf "$url" >/dev/null 2>&1; then
    printf '  OK  %s → %s\n' "$label" "$url"
  else
    printf '  FAIL %s → %s\n' "$label" "$url"
    FAIL=1
  fi
}

echo "=== Genius stack (WS GPU :8003) ==="
check "llm-genius health" "http://127.0.0.1:8003/health"
check "llm-genius models" "$GENIUS"

echo ""
echo "=== Product env (from ${ENV_FILE}) ==="
if [[ -f "$ENV_FILE" ]]; then
  grep -E '^(SHINRAI_BE_GENIUS_URL|SHINRAI_FACTORY_VISION_URL|FACTORY_GENIUS_URL|SHINRAI_GENIUS_MODEL)=' "$ENV_FILE" 2>/dev/null || true
fi

echo ""
echo "=== core-be container env ==="
docker inspect shinrai-core-be --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null \
  | grep -E 'SHINRAI_GENIUS|FACTORY_GENIUS|RUNTIME_PORT' || echo "(core-be not running)"

echo ""
echo "=== factory sidecar env ==="
docker inspect shinrai-factory --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null \
  | grep -E 'FACTORY_GENIUS|FACTORY_MESH' || echo "(factory not running)"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi
# shellcheck source=lib/ws-product-env.sh
source "$SCRIPT_DIR/lib/ws-product-env.sh"
shinrai_runtime_resync_products || { echo "hermes product list rejected" >&2; exit 1; }

echo ""
echo "=== Agent runtimes (hermes → genius proxy) ==="
for product in "${SHINRAI_RUNTIME_PRODUCTS[@]}"; do
  p="$(shinrai_runtime_port_for "$product")"
  if curl -sf "http://127.0.0.1:${p}/health" >/dev/null 2>&1; then
    printf '  OK  runtime %s :%s\n' "$product" "$p"
  else
    printf '  --  runtime %s :%s (not up)\n' "$product" "$p"
  fi
done

echo ""
if [[ "$FAIL" -eq 0 ]]; then
  echo "PASS — WS genius reachable; licensed runtimes should route vision/agent via :8003"
else
  echo "FAIL — fix genius stack: bash ops/ws-llm-switch.sh product"
  exit 1
fi
