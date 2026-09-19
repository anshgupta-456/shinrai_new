# Start Gemma 4 12B QAT + mmproj on H200 loopback :8005 for Factory vision (gpurun).
# Latest Q4: unsloth/gemma-4-12B-it-qat-GGUF → gemma-4-12B-it-qat-UD-Q4_K_XL.gguf + mmproj-F16.
# Download: bash ops/h200-download-gemma12b-qat-q4.sh
# COLD sidecar — do NOT use Spark warm12 when max_llm_residents=1 (that demotes genius).
# Run ON the H200: bash ops/h200-start-gemma12b-8005.sh
#
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
set -euo pipefail

LOG="${GEMMA12B_LOG:-$HOME/logs/gemma12b-factory-vision.log}"
BIN="${GEMMA12B_BIN:-${QWEN9B_BIN:-$HOME/llamacpp/llama-server}}"
LIBDIR="${GEMMA12B_LIBDIR:-${QWEN9B_LIBDIR:-$HOME/llamacpp}}"
MODEL="${GEMMA12B_MODEL:-$HOME/ansh/models/gemma-4-12B-it/gemma-4-12B-it-qat-UD-Q4_K_XL.gguf}"
MMPROJ="${GEMMA12B_MMPROJ:-$HOME/ansh/models/gemma-4-12B-it/mmproj-F16.gguf}"
PORT="${GEMMA12B_PORT:-8005}"
ALIAS="${GEMMA12B_ALIAS:-factory-vision}"
SPARK_ROOT="${SPARK_ROOT:-$HOME/ansh/shinrai/shinrai_new/projects/spark}"
PLUGIN_DIR="${SPARK_ROOT}/models/gemma-4-12b-it"

# Prefer staged Spark plugin artifacts when present (swap = replace that folder).
if [[ -z "${GEMMA12B_MODEL:-}" && -e "$PLUGIN_DIR/weights.gguf" ]]; then
  MODEL="$PLUGIN_DIR/weights.gguf"
fi
if [[ -z "${GEMMA12B_MMPROJ:-}" && -e "$PLUGIN_DIR/mmproj.gguf" ]]; then
  MMPROJ="$PLUGIN_DIR/mmproj.gguf"
fi

# Fall back to older classic Q4_K_M if latest QAT UD-Q4 not present yet.
if [[ ! -f "$MODEL" && -f "$HOME/ansh/models/gemma-4-12B-it/gemma-4-12B-it-Q4_K_M.gguf" ]]; then
  echo "[h200-gemma12b] WARN: QAT UD-Q4_K_XL missing — falling back to classic Q4_K_M (needs mmproj for vision)"
  MODEL="$HOME/ansh/models/gemma-4-12B-it/gemma-4-12B-it-Q4_K_M.gguf"
fi

mkdir -p "$(dirname "$LOG")"
export LD_LIBRARY_PATH="${LIBDIR}:${LD_LIBRARY_PATH:-}"

if curl -fsS --max-time 2 "http://127.0.0.1:${PORT}/v1/models" >/dev/null 2>&1; then
  echo "[h200-gemma12b] already healthy on :${PORT}"
  exit 0
fi

[[ -x "$BIN" ]] || { echo "missing llama-server: $BIN" >&2; exit 1; }
[[ -f "$MODEL" ]] || { echo "missing model: $MODEL" >&2; exit 1; }
[[ -f "$MMPROJ" ]] || { echo "missing mmproj: $MMPROJ (set GEMMA12B_MMPROJ)" >&2; exit 1; }

command -v gpurun >/dev/null || { echo "gpurun missing" >&2; exit 1; }

fuser -k "${PORT}/tcp" 2>/dev/null || true
sleep 1

nohup gpurun -g 1 "$BIN" \
  -m "$MODEL" \
  --mmproj "$MMPROJ" \
  --alias "$ALIAS" \
  --chat-template-kwargs '{"enable_thinking":false}' \
  -ngl 999 -fa on -c 16384 -np 1 \
  --jinja --reasoning-budget 0 \
  -t 6 --host 127.0.0.1 --port "$PORT" \
  >"$LOG" 2>&1 &

echo "[h200-gemma12b] launched pid=$! port=${PORT} alias=${ALIAS} log=${LOG}"
echo "[h200-gemma12b] waiting for /v1/models (may queue if GPUs busy)…"
for i in $(seq 1 90); do
  if curl -fsS --max-time 2 "http://127.0.0.1:${PORT}/v1/models" >/dev/null 2>&1; then
    echo "[h200-gemma12b] HEALTHY on :${PORT} after ${i}s"
    curl -fsS --max-time 3 "http://127.0.0.1:${PORT}/v1/models" | head -c 400
    echo
    exit 0
  fi
  sleep 3
done

echo "[h200-gemma12b] NOT UP yet — check gpurun --status and $LOG" >&2
tail -40 "$LOG" >&2 || true
exit 1
