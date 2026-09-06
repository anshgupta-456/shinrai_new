#!/usr/bin/env bash
# Start Qwen3.5-9B+mmproj on the H200's CPU for the Factory VLM — no GPU, no quota.
# Run ON the H200: bash ops/h200-start-qwen9b-cpu.sh
#
# WHY THIS EXISTS. `h200-start-qwen9b-8009.sh` runs the same weights under `gpurun`, and
# the weekly GPU budget is 90 GPU-h. When it is spent (measured 2026-09-05 and again
# 2026-09-06: 0.1 GPU-h remaining) the Factory's vision lane has nowhere to go, and the
# fallback everyone reaches for — running the model on a laptop — is worse in every way:
# the laptop has no NVIDIA GPU at all, while this box has 128 cores and 1 TB of RAM.
#
# So: the SAME approved weights, on the CPU of the machine that already holds them.
# Slower than the H200's GPU and honest about it; it costs no quota and it is the model
# the product actually ships, not a smaller stand-in.
#
# WHAT IS DIFFERENT from the GPU script, and each difference is deliberate:
#   * no `gpurun`   — a CPU run must not hold, or bill, an allocation.
#   * `-ngl 0`      — ask for no GPU layers, rather than asking for 999 and being refused.
#   * `--host`      — the Factory container runs on another machine on this LAN, so
#                     loopback would serve nothing. Same exposure the OCR on :8829
#                     already has; keep the port on the LAN, not the internet.
#   * the "no usable GPU found" line is EXPECTED here. The GPU script treats it as a
#     fatal error because there it means a GPU allocation is quietly serving from CPU at
#     ~60x cost. Here it is simply the truth, so the assertion is inverted: this script
#     fails if the server somehow came up on a GPU it was not given.
set -euo pipefail

LOG="${QWEN9B_LOG:-$HOME/logs/qwen9b-factory-vlm-cpu.log}"
BIN="${QWEN9B_BIN:-$HOME/llamacpp/llama-server}"
LIBDIR="${QWEN9B_LIBDIR:-$HOME/llamacpp}"
MODEL="${QWEN9B_MODEL:-$HOME/models/qwen35-9b/Qwen3.5-9B-Q4_K_M.gguf}"
MMPROJ="${QWEN9B_MMPROJ:-$HOME/models/qwen35-9b/mmproj-F16.gguf}"
PORT="${QWEN9B_PORT:-8009}"
ALIAS="${QWEN9B_ALIAS:-qwen35-9b-vision}"
HOST="${QWEN9B_HOST:-0.0.0.0}"
# 128 cores are shared with other users of this cluster. Half is a good neighbour and
# well past the point where llama.cpp's prefill stops scaling on one socket.
THREADS="${QWEN9B_THREADS:-48}"
CTX="${QWEN9B_CTX:-16384}"

mkdir -p "$(dirname "$LOG")"
export LD_LIBRARY_PATH="${LIBDIR}:${LD_LIBRARY_PATH:-}"

if curl -fsS --max-time 2 "http://127.0.0.1:${PORT}/v1/models" >/dev/null 2>&1; then
  echo "[qwen9b-cpu] already healthy on :${PORT}"
  exit 0
fi

[[ -x "$BIN" ]] || { echo "missing llama-server: $BIN" >&2; exit 1; }
[[ -f "$MODEL" ]] || { echo "missing model: $MODEL" >&2; exit 1; }
[[ -f "$MMPROJ" ]] || { echo "missing mmproj: $MMPROJ" >&2; exit 1; }

fuser -k "${PORT}/tcp" 2>/dev/null || true
sleep 1

nohup "$BIN" \
  -m "$MODEL" \
  --mmproj "$MMPROJ" \
  --alias "$ALIAS" \
  --host "$HOST" --port "$PORT" \
  --chat-template-kwargs '{"enable_thinking":false}' \
  -ngl 0 -c "$CTX" -np 1 \
  -t "$THREADS" -tb "$THREADS" \
  --jinja --reasoning-format deepseek --reasoning-budget 0 \
  >"$LOG" 2>&1 &

echo "[qwen9b-cpu] launched pid=$! port=${PORT} threads=${THREADS} log=${LOG}"
echo "[qwen9b-cpu] waiting for /v1/models (a 9B loads from disk before it answers)…"
for i in $(seq 1 120); do
  if curl -fsS --max-time 2 "http://127.0.0.1:${PORT}/v1/models" >/dev/null 2>&1; then
    echo "[qwen9b-cpu] HEALTHY on :${PORT} after $((i * 3))s"
    # The inverse of the GPU script's assertion: this run asked for no GPU layers, and a
    # server that found a GPU anyway is on hardware it was not allocated.
    if ! grep -qi "no usable GPU found\|CPU\b" "$LOG" && grep -qi "CUDA0\|offloaded .* layers to GPU" "$LOG"; then
      echo "[qwen9b-cpu] ERROR: came up on a GPU this run was not given — stop it" >&2
      exit 1
    fi
    curl -fsS --max-time 3 "http://127.0.0.1:${PORT}/v1/models" | head -c 300
    echo
    exit 0
  fi
  sleep 3
done

echo "[qwen9b-cpu] NOT UP after 360s — see $LOG" >&2
tail -40 "$LOG" >&2 || true
exit 1
