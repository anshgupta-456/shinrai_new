#!/usr/bin/env bash
# forge-tunnel.sh — open the loopback tunnel to the WS Forgejo (127.0.0.1:3000).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Forgejo binds 127.0.0.1 ON THE WS (hardening doctrine — nothing plaintext on
# the LAN/tailnet). The Mac reaches it through this ssh -L tunnel:
#   bash ops/forge-tunnel.sh           # foreground tunnel on localhost:3000
#   git remote add forge http://localhost:3000/shristyverse/<repo>.git
#   git push forge main
#
# NB: WSL runs networkingMode=mirrored, so the WSL loopback IS the Windows
# loopback — the tunnel lands directly on Forgejo.
set -euo pipefail
HOST="${1:-shristyverse-win}"
echo "[forge-tunnel] localhost:3000 → ${HOST} loopback (Ctrl-C to close)"
exec ssh -o BatchMode=yes -N -L 3000:127.0.0.1:3000 "${HOST}"
