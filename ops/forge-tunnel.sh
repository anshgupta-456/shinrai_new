#!/usr/bin/env bash
# forge-tunnel.sh — open the loopback tunnel to the WS Forgejo.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Forgejo binds 127.0.0.1 ON THE WS (hardening doctrine — nothing plaintext on
# the LAN/tailnet). The Mac reaches it through this ssh -L tunnel:
#   bash ops/forge-tunnel.sh           # foreground tunnel on localhost:13000
#   git remote add forge http://localhost:13000/shristyverse/<repo>.git
#   git push forge main
#
# NB: WSL runs networkingMode=mirrored, so the WSL loopback IS the Windows
# loopback — the tunnel lands directly on Forgejo.
set -euo pipefail
HOST="${1:-shristyverse-win}"
LOCAL_PORT="${FORGEJO_LOCAL_PORT:-13000}"
# The rebuilt Forgejo service currently binds WSL loopback :3010. Keep this
# configurable so a future port migration does not require changing remotes.
REMOTE_PORT="${FORGEJO_HTTP_PORT:-3010}"
echo "[forge-tunnel] localhost:${LOCAL_PORT} -> ${HOST}:${REMOTE_PORT} loopback (Ctrl-C to close)"
exec ssh -o BatchMode=yes -o ExitOnForwardFailure=yes -N \
  -L "${LOCAL_PORT}:127.0.0.1:${REMOTE_PORT}" "${HOST}"
