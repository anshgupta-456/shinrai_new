#!/usr/bin/env bash
# ws-runtime-restart.sh — restart BOTH hermes runtime gateways on the WS.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Encodes the two lessons that cost a live outage on 2026-06-12:
# - SHINRAI_HERMES_VENV must point at the WS venv (~/.shinrai/hermes-venv);
#   run-api-server.sh's in-tree default does not exist on the WS.
# - setsid + </dev/null is the ONLY detach that survives ssh+wsl session
#   teardown (plain nohup children die with the wsl relay).
# Run ON the WS:  bash ops/ws-runtime-restart.sh
set -euo pipefail

SCRIPT_DIR="${BASH_SOURCE[0]%/*}"
[[ "$SCRIPT_DIR" != "${BASH_SOURCE[0]}" ]] || SCRIPT_DIR=.
# shellcheck source=ops/lib/ws-product-env.sh
source "$SCRIPT_DIR/lib/ws-product-env.sh"
shinrai_unexport_sensitive_variables
SCRIPT_DIR="$(cd -P -- "$SCRIPT_DIR" && pwd -P)"

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
ENV_FILE="${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}"
RUN_API="$REPO/projects/shinrai/agents/runtime/run-api-server.sh"
RUNTIME_ROOT="${SHINRAI_RUNTIME_ROOT:-$HOME/.shinrai/runtime}"
LOGS="$RUNTIME_ROOT/logs"
SHINRAI_HERMES_VENV="${SHINRAI_HERMES_VENV:-$HOME/.shinrai/hermes-venv}"

# Prefer the full resync (key sync + all four gateways + core-be) when available.
RESYNC="$REPO/ops/ws-runtime-resync.sh"
if [[ -x "$RESYNC" ]]; then
  shinrai_build_runtime_control_env \
    "$REPO" "$ENV_FILE" "$RUNTIME_ROOT" "$SHINRAI_HERMES_VENV" "${SHINRAI_RUNTIME_BIND_HOST:-}"
  exec env -i "${SHINRAI_RUNTIME_CONTROL_ENV[@]}" bash "$RESYNC"
fi

# Standalone fallback uses the same explicit child allowlist as deploy/resync.
SEARXNG_URL="${SHINRAI_SEARXNG_URL:-${SEARXNG_URL:-http://127.0.0.1:8230}}"
SHINRAI_FASTLANE_URL="${SHINRAI_FASTLANE_URL:-http://127.0.0.1:8004/v1}"
SHINRAI_GENIUS_MODEL="${SHINRAI_GENIUS_MODEL:-shinrai-genius}"
SHINRAI_FASTLANE_MODEL="${SHINRAI_FASTLANE_MODEL:-shinrai-fast}"
shinrai_build_runtime_child_env

mkdir -p "$LOGS"
if command -v sudo >/dev/null 2>&1; then
  sudo pkill -f "hermes_cli.main gateway" 2>/dev/null || true
else
  pkill -f "hermes_cli.main gateway" 2>/dev/null || true
fi
sleep 2
for product in corporate education corporate-fast education-fast; do
  [[ -f "$RUNTIME_ROOT/$product/.env" ]] || continue
  rm -f "$RUNTIME_ROOT/$product/gateway.pid" "$RUNTIME_ROOT/$product/gateway.lock"
  setsid nohup env -i "${SHINRAI_RUNTIME_CHILD_ENV[@]}" \
    bash "$RUN_API" "$RUNTIME_ROOT/$product" >> "$LOGS/$product.log" 2>&1 < /dev/null &
done
sleep 10
for port in 8801 8802 8803 8804; do
  printf ':%s %s\n' "$port" "$(curl -s -m 5 "http://127.0.0.1:$port/health" 2>/dev/null | head -c 60 || echo down)"
done
pgrep -af "hermes_cli.main gateway" | grep -cv grep || true
