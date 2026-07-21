#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

if [[ "$#" -ne 4 || "$1" != "--manifest" || "$2" != "/evaluation/cases.json" || "$3" != "--output" || "$4" != "/results/report.json" ]]; then
  echo "fixed evaluation arguments are required" >&2
  exit 64
fi

export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1
export HF_HUB_DISABLE_TELEMETRY=1 DO_NOT_TRACK=1 TOKENIZERS_PARALLELISM=false

readonly MODEL_ROOT="/models/baidu/Unlimited-OCR/2a06ebf2d6f600f95fd2b99f6ccdee18a52e3b8f"
readonly PROVENANCE="/opt/shinrai/legal/model-provenance.json"
readonly SERVER_LOG="/tmp/shinrai-vllm.log"

python3 /opt/shinrai/eval/verify_model.py \
  --model-root "$MODEL_ROOT" \
  --provenance "$PROVENANCE" >/dev/null

server_pid=""
cleanup() {
  local status=$?
  trap - EXIT INT TERM HUP
  if [[ -n "$server_pid" ]] && kill -0 "$server_pid" 2>/dev/null; then
    kill -TERM "$server_pid" 2>/dev/null || true
    for _ in {1..30}; do
      kill -0 "$server_pid" 2>/dev/null || break
      sleep 1
    done
    kill -KILL "$server_pid" 2>/dev/null || true
  fi
  wait "$server_pid" 2>/dev/null || true
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT TERM HUP

# The dedicated image contains vLLM's in-tree model and processor. No upstream
# Python from the model snapshot is present or trusted.
vllm serve "$MODEL_ROOT" \
  --served-model-name shinrai-unlimited-ocr-eval \
  --model-impl vllm \
  --dtype bfloat16 \
  --max-model-len 32768 \
  --max-num-seqs 1 \
  --gpu-memory-utilization 0.25 \
  --limit-mm-per-prompt '{"image":1}' \
  --logits_processors vllm.model_executor.models.unlimited_ocr:NGramPerReqLogitsProcessor \
  --no-enable-prefix-caching \
  --mm-processor-cache-gb 0 \
  --generation-config vllm \
  --disable-log-requests \
  --disable-log-stats \
  --host 127.0.0.1 \
  --port 8080 >"$SERVER_LOG" 2>&1 &
server_pid=$!

ready=0
for _ in {1..180}; do
  if ! kill -0 "$server_pid" 2>/dev/null; then
    echo "local evaluator server exited during startup" >&2
    exit 70
  fi
  if python3 - <<'PY'
import urllib.request

try:
    with urllib.request.urlopen("http://127.0.0.1:8080/health", timeout=2) as response:
        raise SystemExit(0 if response.status == 200 else 1)
except Exception:
    raise SystemExit(1)
PY
  then
    ready=1
    break
  fi
  sleep 1
done
[[ "$ready" == "1" ]] || { echo "local evaluator server did not become healthy" >&2; exit 70; }

python3 /opt/shinrai/eval/harness.py "$@"
