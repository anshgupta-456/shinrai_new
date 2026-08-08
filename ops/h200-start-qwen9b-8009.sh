#!/usr/bin/env bash
# Start Qwen3.5-9B+mmproj on H200 loopback :8009 for Factory VLM (gpurun).
# Run ON the H200: bash ops/h200-start-qwen9b-8009.sh
set -euo pipefail

LOG="${QWEN9B_LOG:-$HOME/logs/qwen9b-factory-vlm.log}"
BIN="${QWEN9B_BIN:-$HOME/llamacpp/llama-server}"
LIBDIR="${QWEN9B_LIBDIR:-$HOME/llamacpp}"
MODEL="${QWEN9B_MODEL:-$HOME/models/qwen35-9b/Qwen3.5-9B-Q4_K_M.gguf}"
MMPROJ="${QWEN9B_MMPROJ:-$HOME/models/qwen35-9b/mmproj-F16.gguf}"
PORT="${QWEN9B_PORT:-8009}"
ALIAS="${QWEN9B_ALIAS:-qwen35-9b-vision}"

mkdir -p "$(dirname "$LOG")"
export LD_LIBRARY_PATH="${LIBDIR}:${LD_LIBRARY_PATH:-}"

if curl -fsS --max-time 2 "http://127.0.0.1:${PORT}/v1/models" >/dev/null 2>&1; then
  echo "[h200-qwen9b] already healthy on :${PORT}"
  exit 0
fi

[[ -x "$BIN" ]] || { echo "missing llama-server: $BIN" >&2; exit 1; }
[[ -f "$MODEL" ]] || { echo "missing model: $MODEL" >&2; exit 1; }
[[ -f "$MMPROJ" ]] || { echo "missing mmproj: $MMPROJ" >&2; exit 1; }

command -v gpurun >/dev/null || { echo "gpurun missing" >&2; exit 1; }

fuser -k "${PORT}/tcp" 2>/dev/null || true
sleep 1

# Background under gpurun so the SSH session can exit; log captures broker + server.
nohup gpurun -g 1 "$BIN" \
  -m "$MODEL" \
  --mmproj "$MMPROJ" \
  --alias "$ALIAS" \
  --chat-template-kwargs '{"enable_thinking":false}' \
  -ngl 999 -fa on -c 32768 -np 1 \
  --jinja --reasoning-format deepseek --reasoning-budget 0 \
  -t 6 --host 127.0.0.1 --port "$PORT" \
  >"$LOG" 2>&1 &

echo "[h200-qwen9b] launched pid=$! port=${PORT} log=${LOG}"
echo "[h200-qwen9b] waiting for /v1/models (may queue if GPUs busy)…"
for i in $(seq 1 90); do
  if curl -fsS --max-time 2 "http://127.0.0.1:${PORT}/v1/models" >/dev/null 2>&1; then
    echo "[h200-qwen9b] HEALTHY on :${PORT} after ${i}s"
    curl -fsS --max-time 3 "http://127.0.0.1:${PORT}/v1/models" | head -c 400
    echo
    exit 0
  fi
  sleep 3
done

echo "[h200-qwen9b] NOT UP yet — check gpurun --status and $LOG" >&2
tail -40 "$LOG" >&2 || true
exit 1
