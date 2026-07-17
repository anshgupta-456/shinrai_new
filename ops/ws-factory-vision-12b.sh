#!/usr/bin/env bash
# ws-factory-vision-12b.sh — ESCAPE HATCH: dedicated Gemma-4 12B + mmproj vision
# server (:8005) for FACTORY sketch → SketchIR. Producer: SHRISTYVERSE G.K (JAPAN).
#
# RETIRED AS THE DEFAULT 2026-07-02: the restored 26B-A4B genius (:8003) carries
# its own mmproj and A/B-beat this 12B on real sketches (plate+holes, JA phi-disk),
# so factory vision now points at the genius (compose default). Use this script
# ONLY when a deployment's genius lacks an mmproj; then set in ~/.shinrai/product.env:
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
PID_FILE="${FACTORY_VISION_PID_FILE:-/home/dev/.shinrai/factory-vision-12b.pid}"

[[ -x "$BIN" ]] || { echo "llama-server binary not found: $BIN" >&2; exit 1; }
[[ -f "$MODEL" ]] || { echo "model not found: $MODEL" >&2; exit 1; }
[[ -f "$MMPROJ" ]] || { echo "mmproj not found: $MMPROJ" >&2; exit 1; }

mkdir -p "$(dirname "$LOG")"
if [[ -f "$PID_FILE" ]]; then
  old_pid="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [[ "$old_pid" =~ ^[0-9]+$ ]] && kill -0 "$old_pid" 2>/dev/null; then
    kill "$old_pid" 2>/dev/null || true
    for _ in 1 2 3 4 5; do
      kill -0 "$old_pid" 2>/dev/null || break
      sleep 1
    done
  fi
  rm -f "$PID_FILE"
fi

# setsid so the server survives the transient ssh→wsl session that launched it.
setsid bash -c "exec '$BIN' -m '$MODEL' --mmproj '$MMPROJ' -ngl 999 -fa on \
  -c ${CTX} -np 1 --alias factory-vision --host 0.0.0.0 --port ${PORT} \
  --jinja --chat-template-kwargs '{\"enable_thinking\":false}' \
  --reasoning-budget 0 --metrics >>'$LOG' 2>&1" < /dev/null &
echo "$!" >"$PID_FILE"
disown || true
sleep 2
echo "[ws-factory-vision-12b] launched on :${PORT} (alias factory-vision); pid: $(cat "$PID_FILE"); log: $LOG"
