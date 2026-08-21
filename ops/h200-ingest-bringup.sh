#!/usr/bin/env bash
# Bring up ingest sidecar :8209 on H200 (CPU) → PaddleOCR :8829.
# Usage: bash ops/h200-ingest-bringup.sh
set -euo pipefail

ROOT="${SHINRAI_WS_ROOT:-$HOME/ansh/shinrai/shinrai_new}"
INGEST="$ROOT/projects/shinrai/ingest"
PORT="${SHINRAI_INGEST_PORT:-8209}"
OCR_URL="${SHINRAI_OCR_URL:-http://127.0.0.1:8829/ocr}"
UV="${UV:-$HOME/.local/bin/uv}"

cd "$INGEST"
if [[ ! -x "$UV" ]]; then
  echo "ERROR: uv missing at $UV" >&2
  exit 1
fi

# Paddle must be up
if ! curl -sf "http://127.0.0.1:8829/health" >/dev/null; then
  echo "ERROR: PaddleOCR :8829 not healthy — run ops/h200-paddle-ocr-bringup.sh first" >&2
  exit 1
fi

echo "== ingest venv =="
if [[ ! -d .venv ]]; then
  "$UV" venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
"$UV" sync 2>/dev/null || "$UV" pip install -e .

export SHINRAI_OCR_URL="$OCR_URL"
# per-page engine choice; needs SHINRAI_OCR_LANGS=japan,en on :8829
export SHINRAI_OCR_LANGUAGE="${SHINRAI_OCR_LANGUAGE:-auto}"
export HF_HUB_OFFLINE=1

pkill -f "uvicorn shinrai_ingest.server:app --host 127.0.0.1 --port ${PORT}" 2>/dev/null || true
sleep 1

echo "== start ingest on :${PORT} (OCR=$OCR_URL) =="
nohup python -m uvicorn shinrai_ingest.server:app --host 127.0.0.1 --port "$PORT" \
  >/tmp/ingest-${PORT}.log 2>&1 &
echo "pid=$!"
for i in $(seq 1 60); do
  if curl -sf "http://127.0.0.1:${PORT}/health" >/dev/null; then
    echo "ingest ready"
    curl -sS "http://127.0.0.1:${PORT}/health"; echo
    exit 0
  fi
  sleep 2
done
echo "ERROR: ingest not healthy — /tmp/ingest-${PORT}.log" >&2
tail -40 "/tmp/ingest-${PORT}.log" >&2 || true
exit 1
