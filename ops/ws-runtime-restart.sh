#!/usr/bin/env bash
# ws-runtime-restart.sh — restart licensed hermes runtime gateways on the WS.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Encodes the two lessons that cost a live outage on 2026-06-12:
# - SHINRAI_HERMES_VENV must point at the WS venv (~/.shinrai/hermes-venv);
#   run-api-server.sh's in-tree default does not exist on the WS.
# - setsid + </dev/null is the ONLY detach that survives ssh+wsl session
#   teardown (plain nohup children die with the wsl relay).
# Run ON the WS:  bash ops/ws-runtime-restart.sh
# Licensed homes follow SHINRAI_PRODUCTS / SHINRAI_ALLOWED_PRODUCTS (same as resync).
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
RUN_API="$REPO/projects/shinrai/agents/runtime/run-api-server.sh"
RUNTIME_ROOT="${SHINRAI_RUNTIME_ROOT:-$HOME/.shinrai/runtime}"
LOGS="$RUNTIME_ROOT/logs"
export SHINRAI_HERMES_VENV="${SHINRAI_HERMES_VENV:-$HOME/.shinrai/hermes-venv}"

# Prefer the full resync (key sync + licensed gateways + core-be) when available.
RESYNC="$REPO/ops/ws-runtime-resync.sh"
if [[ -x "$RESYNC" ]]; then
  exec bash "$RESYNC"
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}"
if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi
# shellcheck source=lib/ws-product-env.sh
source "$SCRIPT_DIR/lib/ws-product-env.sh"
shinrai_runtime_resync_products || { echo "hermes product list rejected" >&2; exit 1; }

mkdir -p "$LOGS"
if command -v sudo >/dev/null 2>&1; then
  sudo pkill -f "hermes_cli.main gateway" 2>/dev/null || true
else
  pkill -f "hermes_cli.main gateway" 2>/dev/null || true
fi
sleep 2
for product in "${SHINRAI_RUNTIME_PRODUCTS[@]}"; do
  for label in "$product" "${product}-fast"; do
    [[ -f "$RUNTIME_ROOT/$label/.env" ]] || continue
    rm -f "$RUNTIME_ROOT/$label/gateway.pid" "$RUNTIME_ROOT/$label/gateway.lock"
    setsid nohup env SHINRAI_HERMES_VENV="$SHINRAI_HERMES_VENV" \
      bash "$RUN_API" "$RUNTIME_ROOT/$label" >> "$LOGS/$label.log" 2>&1 < /dev/null &
  done
done
sleep 10
for product in "${SHINRAI_RUNTIME_PRODUCTS[@]}"; do
  port="$(shinrai_runtime_port_for "$product")"
  printf ':%s %s\n' "$port" "$(curl -s -m 5 "http://127.0.0.1:$port/health" 2>/dev/null | head -c 60 || echo down)"
  [[ "$product" == "factory" ]] && continue
  fast="$(shinrai_runtime_port_for "${product}-fast")"
  printf ':%s %s\n' "$fast" "$(curl -s -m 5 "http://127.0.0.1:$fast/health" 2>/dev/null | head -c 60 || echo down)"
done
pgrep -af "hermes_cli.main gateway" | grep -cv grep || true
