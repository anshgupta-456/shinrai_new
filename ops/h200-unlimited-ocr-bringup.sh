#!/usr/bin/env bash
# Bring up real Unlimited-OCR (/v1/parse) on H200 under gpurun.
# Replaces the product-OCR contract shim on :9010.
#
# Usage on H200:
#   bash ops/h200-unlimited-ocr-bringup.sh
#
# Requires: gpurun, free GPU (default GPU_ID=2), HF download of baidu/Unlimited-OCR.
set -euo pipefail

ROOT="${SHINRAI_WS_ROOT:-$HOME/ansh/shinrai/shinrai_new}"
UOCR_SRC="$ROOT/projects/shinrai/ingest/unlimited-ocr"
MODEL_DIR="${UOCR_MODEL_DIR:-$HOME/ansh/models/unlimited-ocr}"
PORT="${SHINRAI_UNLIMITED_OCR_PORT:-9010}"
# gpurun -g N = number of GPUs (not device index). Default 1 for single-card OCR.
GPU_ID="${GPU_ID:-1}"
UV="${UV:-$HOME/.local/bin/uv}"
GPURUN_BIN="${GPURUN_BIN:-$(command -v gpurun || true)}"

if [[ -z "$GPURUN_BIN" ]]; then
  echo "ERROR: gpurun required" >&2
  exit 1
fi

echo "== download weights → $MODEL_DIR =="
mkdir -p "$MODEL_DIR"
if [[ ! -f "$MODEL_DIR/config.json" && ! -f "$MODEL_DIR/model.safetensors.index.json" ]]; then
  if command -v hf >/dev/null 2>&1; then
    hf download baidu/Unlimited-OCR --local-dir "$MODEL_DIR"
  elif [[ -x "$UV" ]]; then
    "$UV" tool run --from huggingface_hub hf download baidu/Unlimited-OCR --local-dir "$MODEL_DIR"
  else
    echo "ERROR: install hf (huggingface_hub) to download baidu/Unlimited-OCR" >&2
    exit 1
  fi
else
  echo "weights present"
fi
ls "$MODEL_DIR" | head

echo "== unlimited-ocr venv =="
cd "$UOCR_SRC"
if [[ ! -d .venv ]]; then
  "$UV" venv .venv --python 3.12
fi
# shellcheck disable=SC1091
source .venv/bin/activate
# Torch CUDA — H200 typically CUDA 12.x; use cu124 wheels if cu129 unavailable.
if ! python -c "import torch; assert torch.cuda.is_available()" 2>/dev/null; then
  "$UV" pip install --index-url https://download.pytorch.org/whl/cu124 \
    torch torchvision || \
  "$UV" pip install torch torchvision
fi
"$UV" pip install -r requirements.txt

echo "== stop shim / prior unlimited-ocr on :${PORT} =="
pkill -f h200-product-ocr-contract-shim.py 2>/dev/null || true
pkill -f "uvicorn server:app --host 127.0.0.1 --port ${PORT}" 2>/dev/null || true
fuser -k "${PORT}/tcp" 2>/dev/null || true
sleep 2

export UOCR_MODEL_DIR="$MODEL_DIR"
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1

echo "== start Unlimited-OCR under gpurun -g ${GPU_ID} =="
nohup "$GPURUN_BIN" -g "$GPU_ID" env \
  UOCR_MODEL_DIR="$MODEL_DIR" \
  HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  "$UOCR_SRC/.venv/bin/python" -m uvicorn server:app \
    --host 127.0.0.1 --port "$PORT" \
  >/tmp/unlimited-ocr-${PORT}.log 2>&1 &
echo "pid=$!"

for i in $(seq 1 180); do
  if curl -sf "http://127.0.0.1:${PORT}/health" >/dev/null; then
    body=$(curl -sS "http://127.0.0.1:${PORT}/health")
    echo "health after ${i}s: $body"
    if echo "$body" | grep -q 'product_ocr_contract_shim'; then
      echo "WARN: still shim — waiting for real model…" >&2
    elif echo "$body" | grep -q 'model_loaded.: *true'; then
      echo "Unlimited-OCR ready on :${PORT} (model_loaded=true)"
      echo "SIL_PRODUCT_OCR_URL=http://127.0.0.1:${PORT}/v1/parse"
      exit 0
    elif echo "$body" | grep -q '"status":"healthy"'; then
      echo "listening — waiting for model_loaded=true…"
    fi
  fi
  sleep 5
done
echo "ERROR: Unlimited-OCR not healthy — see /tmp/unlimited-ocr-${PORT}.log" >&2
tail -60 "/tmp/unlimited-ocr-${PORT}.log" >&2 || true
exit 1
