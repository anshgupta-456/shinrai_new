#!/usr/bin/env bash
# ws-factory-vision-12b.sh — dedicated Gemma-4 12B + mmproj vision server (:8005)
# for FACTORY sketch → SketchIR extraction. Producer: SHRISTYVERSE G.K (JAPAN).
#
# The BE genius on :8003 (sarkaar-genius, 12B) runs WITHOUT a projector and 500s
# on image input. This stands up a separate, non-disruptive multimodal server so
# FACTORY vision has a strong (12B) model. Point the factory sidecar at it via
# SHINRAI_FACTORY_VISION_URL / SHINRAI_FACTORY_VISION_MODEL in ~/.shinrai/product.env:
#   SHINRAI_FACTORY_VISION_URL=http://host.docker.internal:8005/v1
#   SHINRAI_FACTORY_VISION_MODEL=factory-vision
#
# Run ON the WS (WSL user dev):  bash ops/ws-factory-vision-12b.sh
set -euo pipefail

BIN="${LLAMA_SERVER_BIN:-/home/dev/.unsloth/llama-cpp-turboquant/build-cuda/bin/llama-server}"
MODEL="${FACTORY_VISION_MODEL_GGUF:-/mnt/d/models/gemma4-qat/12b/gemma-4-12B-it-qat-UD-Q4_K_XL.gguf}"
MMPROJ="${FACTORY_VISION_MMPROJ:-/mnt/e/ai/models-archive/2026-06/gemma4-qat/gemma-4-12B-it-qat-q4_0-gguf/mmproj-gemma-4-12b-it-qat-q4_0.gguf}"
PORT="${FACTORY_VISION_PORT:-8005}"
CTX="${FACTORY_VISION_CTX:-16384}"
LOG="${FACTORY_VISION_LOG:-/home/dev/projects/shristyverse-train/logs/gemma-stack/gemma-12b-vision.log}"

[[ -x "$BIN" ]] || { echo "llama-server binary not found: $BIN" >&2; exit 1; }
[[ -f "$MODEL" ]] || { echo "model not found: $MODEL" >&2; exit 1; }
[[ -f "$MMPROJ" ]] || { echo "mmproj not found: $MMPROJ" >&2; exit 1; }

mkdir -p "$(dirname "$LOG")"
pkill -f "port ${PORT}" 2>/dev/null || true
sleep 1

# setsid so the server survives the transient ssh→wsl session that launched it.
setsid bash -c "exec '$BIN' -m '$MODEL' --mmproj '$MMPROJ' -ngl 999 -fa on \
  -c ${CTX} -np 1 --alias factory-vision --host 0.0.0.0 --port ${PORT} \
  --jinja --metrics >>'$LOG' 2>&1" < /dev/null &
disown || true
sleep 2
echo "[ws-factory-vision-12b] launched on :${PORT} (alias factory-vision); log: $LOG"
