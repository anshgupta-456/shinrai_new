#!/usr/bin/env bash
# genius-tunnel.sh — open the loopback tunnel to the WS llm-genius (127.0.0.1:8003).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# The llm stack binds 127.0.0.1 ON THE WS (hardening doctrine — nothing plaintext
# on the LAN/tailnet). For Mac-side dev (the FE-less e2e harness) this tunnel maps
# the genius to the Mac loopback:
#   bash ops/genius-tunnel.sh          # foreground tunnel on localhost:8003
#   curl http://127.0.0.1:8003/health  # → {"status":"ok"}
# WSL runs networkingMode=mirrored, so the WSL loopback IS the Windows loopback.
set -euo pipefail
HOST="${1:-shristyverse-win}"
echo "[genius-tunnel] localhost:8003 → ${HOST} loopback (Ctrl-C to close)"
exec ssh -o BatchMode=yes -N -L 8003:127.0.0.1:8003 "${HOST}"
