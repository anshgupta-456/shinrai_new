#!/usr/bin/env bash
# vision-tunnel.sh — open the loopback tunnel to the remote VLM (127.0.0.1:8009).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# The H200 serves Qwen3.5-9B + mmproj natively under `gpurun` on :8009 and binds
# loopback only (docker port publishing is blocked on that host — see
# docs/evaluation/ai-test-run.md). This maps it to the local loopback so the
# Factory pipeline's Feature Recognition stage can reach it:
#
#   bash ops/vision-tunnel.sh <user>@<h200-host>     # foreground, Ctrl-C closes
#   curl http://127.0.0.1:8009/v1/models             # → 200 with the model list
#
# Then point the Factory at it (the qwen9b default URL is a CONTAINER name, so the
# URL override is required for a tunnel):
#   FACTORY_VISION_BACKEND=qwen9b
#   FACTORY_QWEN9B_VL_URL=http://127.0.0.1:8009/v1
#
# BatchMode is deliberately NOT set here: unlike genius-tunnel.sh this host may
# need an interactive key passphrase or password, which must be typed at YOUR
# terminal and never captured anywhere.
set -euo pipefail
HOST="${1:-}"
PORT="${2:-8009}"
if [ -z "$HOST" ]; then
    echo "usage: bash ops/vision-tunnel.sh <user>@<host> [port]" >&2
    exit 2
fi
echo "[vision-tunnel] localhost:${PORT} → ${HOST} loopback:${PORT} (Ctrl-C to close)"
exec ssh -N -L "${PORT}:127.0.0.1:${PORT}" "${HOST}"
