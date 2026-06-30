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

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
RUN_API="$REPO/projects/shinrai/agents/runtime/run-api-server.sh"
RUNTIME_ROOT="${SHINRAI_RUNTIME_ROOT:-$HOME/.shinrai/runtime}"
LOGS="$RUNTIME_ROOT/logs"
export SHINRAI_HERMES_VENV="${SHINRAI_HERMES_VENV:-$HOME/.shinrai/hermes-venv}"

# Prefer the full resync (key sync + all four gateways + core-be) when available.
RESYNC="$REPO/ops/ws-runtime-resync.sh"
if [[ -x "$RESYNC" ]]; then
  exec bash "$RESYNC"
fi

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
  setsid nohup env SHINRAI_HERMES_VENV="$SHINRAI_HERMES_VENV" \
    bash "$RUN_API" "$RUNTIME_ROOT/$product" >> "$LOGS/$product.log" 2>&1 < /dev/null &
done
sleep 10
for port in 8801 8802 8803 8804; do
  printf ':%s %s\n' "$port" "$(curl -s -m 5 "http://127.0.0.1:$port/health" 2>/dev/null | head -c 60 || echo down)"
done
pgrep -af "hermes_cli.main gateway" | grep -cv grep || true
