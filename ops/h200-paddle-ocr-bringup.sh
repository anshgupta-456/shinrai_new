#!/usr/bin/env bash
# Bring up PaddleOCR-jpn on H200 :8829 (CPU). Product ingest OCR lane.
# Note: canonical port is 8829 — not 8229 (embed is :8220 on WS).
#
# Usage on H200:
#   bash ops/h200-paddle-ocr-bringup.sh
set -euo pipefail

ROOT="${SHINRAI_WS_ROOT:-$HOME/ansh/shinrai/shinrai_new}"
OCR_DIR="$ROOT/projects/shinrai/ingest/ocr-server"
PORT="${SHINRAI_PADDLE_OCR_PORT:-8829}"
UV="${UV:-$HOME/.local/bin/uv}"

cd "$OCR_DIR"
if [[ ! -x "$UV" ]]; then
  echo "ERROR: uv not found at $UV" >&2
  exit 1
fi

echo "== paddle ocr venv =="
if [[ ! -d .venv ]]; then
  "$UV" venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
"$UV" pip install -r requirements.txt

# japan + en: language=auto re-reads a page the JA model returned with no JA
# script using the Latin model (ocr-server/formatting.prefers_latin_engine).
export SHINRAI_OCR_LANGS="${SHINRAI_OCR_LANGS:-japan,en}"
export SHINRAI_OCR_WARMUP="${SHINRAI_OCR_WARMUP:-japan}"
export SHINRAI_OCR_DET_LIMIT="${SHINRAI_OCR_DET_LIMIT:-2880}"
# Default OFF: angle-cls OneDNN crash → LiteParse "error decoding response body"
# → single-page PNG ingest 422 (H200 2026-08-11). Opt in with =1 after validating.
export SHINRAI_OCR_USE_ANGLE_CLS="${SHINRAI_OCR_USE_ANGLE_CLS:-0}"
export FLAGS_use_mkldnn="${FLAGS_use_mkldnn:-0}"
export CUDA_VISIBLE_DEVICES="${CUDA_VISIBLE_DEVICES:-}"

pkill -f "uvicorn server:app --host 127.0.0.1 --port ${PORT}" 2>/dev/null || true
pkill -f "uvicorn server:app --port ${PORT}" 2>/dev/null || true
sleep 1

echo "== start paddle ocr on :${PORT} =="
nohup python -m uvicorn server:app --host 127.0.0.1 --port "$PORT" \
  >/tmp/paddle-ocr-${PORT}.log 2>&1 &
echo "pid=$!"
for i in $(seq 1 90); do
  if curl -sf "http://127.0.0.1:${PORT}/health" >/dev/null; then
    echo "paddle OCR ready after ${i}s"
    curl -sS "http://127.0.0.1:${PORT}/health"; echo
    exit 0
  fi
  sleep 2
done
echo "ERROR: paddle OCR did not become healthy — see /tmp/paddle-ocr-${PORT}.log" >&2
tail -40 "/tmp/paddle-ocr-${PORT}.log" >&2 || true
exit 1
