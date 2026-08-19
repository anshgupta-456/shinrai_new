#!/usr/bin/env bash
set -euo pipefail
ROOT="$HOME/ansh/shinrai/shinrai_new"
BRAIN="$ROOT/projects/shinrai/brain/shinrai_gbrain"
echo "== verify source_kind JOIN =="
grep -n "d.source_kind" "$BRAIN/nsstore.py" | head -5
grep -n '"source_kind": c.source_kind' "$BRAIN/server.py" | head -5
echo "== stop GBrain =="
PIDF="$HOME/.shinrai/gbrain.pid"
if [[ -f "$PIDF" ]]; then kill "$(cat "$PIDF")" 2>/dev/null || true; rm -f "$PIDF"; fi
pkill -f "uvicorn shinrai_gbrain.server:app" 2>/dev/null || true
fuser -k 8210/tcp 2>/dev/null || true
sleep 2
if curl -sf --max-time 2 http://127.0.0.1:8210/health >/dev/null; then
  echo "ERROR: GBrain still up after kill" >&2
  exit 1
fi
echo "stopped_ok"
cd "$ROOT"
bash ops/h200-hermes-gbrain-bringup.sh --gbrain-only
curl -sf --max-time 5 http://127.0.0.1:8210/health
echo
echo "GBRAIN_RESTARTED"
