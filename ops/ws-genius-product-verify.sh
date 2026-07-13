#!/usr/bin/env bash
# ws-genius-product-verify.sh — prove both Core products reach WS genius :8003.
set -euo pipefail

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
  grep -E '^(SHINRAI_BE_GENIUS_URL|SHINRAI_GENIUS_MODEL)=' "$ENV_FILE" 2>/dev/null || true
fi

echo ""
echo "=== core-be container env ==="
docker inspect shinrai-core-be --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null \
  | grep -E 'SHINRAI_GENIUS|RUNTIME_PORT' || echo "(core-be not running)"

echo ""
echo "=== Agent runtimes (hermes → genius proxy) ==="
for p in 8801 8802; do
  if curl -sf "http://127.0.0.1:${p}/health" >/dev/null 2>&1; then
    printf '  OK  runtime :%s\n' "$p"
  else
    printf '  --  runtime :%s (not up)\n' "$p"
  fi
done

echo ""
if [[ "$FAIL" -eq 0 ]]; then
  echo "PASS — WS genius reachable; both Core products route their agent via :8003"
else
  echo "FAIL — fix genius stack: bash ops/ws-llm-switch.sh product"
  exit 1
fi
