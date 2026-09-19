#!/usr/bin/env bash
# H200 1-GPU AI plane: Spark B1 (genius+embed+rerank) + Unlimited-OCR under ONE gpurun.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Law: max_llm_residents=1 · no Qwen/Qwopus sidecar · no second/third GPU for us.
# Usage ON H200:
#   bash ops/h200-1gpu-plane.sh
#   bash ops/h200-1gpu-plane.sh --status
#   bash ops/h200-1gpu-plane.sh --stop-extras   # kill Qwen :8009 only
#
# Laptop still tunnels :8900/:8910/:9010 — Factory VLM = Pipeline A + genius via :8910.
set -euo pipefail

ROOT="${SHINRAI_WS_ROOT:-$HOME/ansh/shinrai/shinrai_new}"
SPARK_ROOT="${SHINRAI_SPARK_HOME:-${SPARK_ROOT:-$ROOT/projects/spark}}"
UOCR_SRC="${UOCR_SRC:-$ROOT/projects/shinrai/ingest/unlimited-ocr}"
UOCR_MODEL_DIR="${UOCR_MODEL_DIR:-$HOME/ansh/models/unlimited-ocr}"
MODELS_ROOT="${MODELS_ROOT:-$HOME/ansh/models}"
GATEWAY="${SHINRAI_SPARK_BASE_URL:-http://127.0.0.1:8900}"
OCR_PORT="${SHINRAI_UNLIMITED_OCR_PORT:-9010}"
GPU_COUNT="${GPU_COUNT:-1}"
GPURUN_BIN="${GPURUN_BIN:-$(command -v gpurun || true)}"
LLAMA_BIN="${LLAMA_BIN:-$HOME/ansh/llama.cpp/build/bin}"
LOG_DIR="${H200_1GPU_LOG_DIR:-$HOME/logs}"
SUPERVISOR_LOG="$LOG_DIR/h200-1gpu-plane.log"
SPARK_LOG="$LOG_DIR/spark-1gpu.log"
OCR_LOG="$LOG_DIR/unlimited-ocr-1gpu.log"
TOKEN_FILE="${H200_SPARK_TOKEN_FILE:-$HOME/.shinrai/spark-dev-tokens.txt}"
CUTOVER_TOKEN="${SHINRAI_SPARK_TOKEN:-}"
if [[ -z "$CUTOVER_TOKEN" && -f "$TOKEN_FILE" ]]; then
  CUTOVER_TOKEN="$(awk -F: 'NF && $0 !~ /^#/ {print $1; exit}' "$TOKEN_FILE" | tr -d '\r')"
fi
[[ -n "$CUTOVER_TOKEN" ]] || die "set SHINRAI_SPARK_TOKEN or $TOKEN_FILE"
export SHINRAI_SPARK_TOKEN="$CUTOVER_TOKEN"
CUTOVER_TENANT="${H200_SPARK_CUTOVER_TENANT:-dev-tenant}"

MODE=up
for arg in "$@"; do
  case "$arg" in
    --status) MODE=status ;;
    --stop-extras) MODE=stop-extras ;;
    --up) MODE=up ;;
    -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
  esac
done

die() { echo "ERROR: $*" >&2; exit 1; }
log() { printf '[h200-1gpu] %s\n' "$*"; }

[[ -n "$GPURUN_BIN" ]] || die "gpurun required"
mkdir -p "$LOG_DIR"

auth_hdr() {
  if [[ -n "${SHINRAI_SPARK_TOKEN:-$CUTOVER_TOKEN}" ]]; then
    printf -- '-HAuthorization: Bearer %s' "${SHINRAI_SPARK_TOKEN:-$CUTOVER_TOKEN}"
  fi
}

spark_live() {
  local tok="${SHINRAI_SPARK_TOKEN:-$CUTOVER_TOKEN}"
  curl -fsS --max-time 3 -H "Authorization: Bearer ${tok}" "$GATEWAY/health/live" >/dev/null 2>&1
}

ocr_ok() {
  curl -fsS --max-time 3 "http://127.0.0.1:${OCR_PORT}/health" >/dev/null 2>&1
}

qwen_up() {
  curl -fsS --max-time 2 http://127.0.0.1:8009/v1/models >/dev/null 2>&1
}

one_gpu_wrapper_alive() {
  local pid
  [[ -f "$LOG_DIR/h200-1gpu-gpurun.pid" ]] || return 1
  pid="$(cat "$LOG_DIR/h200-1gpu-gpurun.pid" 2>/dev/null || true)"
  [[ -n "$pid" ]] || return 1
  kill -0 "$pid" 2>/dev/null
}

gpurun_job_count() {
  pgrep -af 'gpurun -g' 2>/dev/null | grep -vc grep || true
}

stop_extras() {
  log "stopping extra-GPU sidecars (Qwen :8009, Gemma12B :8005)"
  fuser -k 8009/tcp 2>/dev/null || true
  fuser -k 8005/tcp 2>/dev/null || true
  pkill -f 'qwen35-9b|Qwen3.5-9B|--port 8009' 2>/dev/null || true
  pkill -f 'gemma-4-12B|--port 8005' 2>/dev/null || true
  log "extras stopped (only Spark+OCR may keep a GPU)"
}

status() {
  gpurun --status || true
  spark_live && log "Spark :8900 LIVE" || log "Spark :8900 DOWN"
  ocr_ok && log "OCR :${OCR_PORT} UP" || log "OCR :${OCR_PORT} DOWN"
  qwen_up && log "Qwen :8009 UP (UNEXPECTED on 1-GPU plane)" || log "Qwen :8009 DOWN (expected)"
  curl -fsS --max-time 2 http://127.0.0.1:8005/v1/models >/dev/null 2>&1 \
    && log "Gemma12B :8005 UP (UNEXPECTED on 1-GPU plane)" \
    || log "Gemma12B :8005 DOWN (expected)"
  one_gpu_wrapper_alive && log "1-GPU gpurun wrapper ALIVE" || log "1-GPU gpurun wrapper DOWN"
  log "gpurun -g processes: $(gpurun_job_count)"
  ss -ltn | grep -E '8900|8910|9010|8009|8005|8080|8081|8082' || true
}

# Inner supervisor runs INSIDE gpurun so Spark + OCR share the same GPU.
supervisor() {
  export PATH="$LLAMA_BIN:$PATH"
  export SPARK_ENV=development
  export SPARK_CONFIG_DIR="$SPARK_ROOT/config"
  export SPARK_MODELS__REGISTRY_ROOT="$SPARK_ROOT/models"
  export SPARK_MODELS__REQUIRE_SIGNATURES=false
  export SPARK_MODELS__MAX_LLM_RESIDENTS=1
  export SPARK_MODELS__MAX_NON_LLM_RESIDENTS=4
  # KV lease TTL tracks admission_timeout_ms. Default 200ms expires while queued.
  export SPARK_SCHEDULER__ADMISSION_TIMEOUT_MS="${SPARK_SCHEDULER__ADMISSION_TIMEOUT_MS:-120000}"
  export SPARK_MODELS__REQUEST_PATH_RESIDENCY=true
  # Leave ~20GB headroom on the card for Unlimited-OCR (PyTorch).
  export SPARK_MEMORY__TOTAL_DEVICE_BYTES=144000000000
  export SPARK_MEMORY__RESERVE_BYTES=6000000000
  export SPARK_MEMORY__WEIGHTS_POOL_BYTES=29500000000
  export SPARK_MEMORY__ACTIVATION_POOL_BYTES=12000000000
  export SPARK_MEMORY__KV_POOL_BYTES=70000000000
  export SPARK_ENGINE_RESERVE_BYTES=6000000000
  export SPARK_ENGINE_KV_POOL_BYTES=70000000000
  export SPARK_ENGINE__MODE=remote
  export SPARK_ENGINE__LAUNCH=spawn
  export SPARK_ENGINE__UDS_PATH=/tmp/spark-engine-1gpu.sock
  export SPARK_SECURITY__IDENTITY_MODE=token
  export SPARK_SECURITY__TOKEN_FILE="$TOKEN_FILE"
  export UOCR_MODEL_DIR="$UOCR_MODEL_DIR"
  export HF_HUB_OFFLINE=1
  export TRANSFORMERS_OFFLINE=1

  mkdir -p "$(dirname "$TOKEN_FILE")"
  printf '%s:%s\n' "$CUTOVER_TOKEN" "$CUTOVER_TENANT" >"$TOKEN_FILE"
  chmod 600 "$TOKEN_FILE" || true

  cd "$SPARK_ROOT"
  ln -sfn "$MODELS_ROOT/retrieval/bge-m3-FP16.gguf" models/bge-m3/weights.gguf
  ln -sfn "$MODELS_ROOT/retrieval/bge-reranker-v2-m3-FP16.gguf" models/bge-reranker-v2-m3/weights.gguf
  ln -sfn "$MODELS_ROOT/gemma-4-26B-A4B-it/gemma-4-26B-A4B-it-Q4_0.gguf" models/gemma-4-26b-a4b-qat/weights.gguf
  for m in bge-m3 bge-reranker-v2-m3 gemma-4-26b-a4b-qat; do
    printf 'dummy\n' > "models/${m}/model.yaml.minisig"
  done

  pkill -f 'python -m spark_engine' 2>/dev/null || true
  pkill -f 'python -m spark$' 2>/dev/null || true
  pkill -f "uvicorn server:app --host 127.0.0.1 --port ${OCR_PORT}" 2>/dev/null || true
  # Do NOT kill :8910 (thin OpenAI proxy — CPU only). Spark llama ports only.
  for p in 8080 8081 8082 8900 "$OCR_PORT"; do
    fuser -k "${p}/tcp" 2>/dev/null || true
  done
  sleep 2

  log "starting Spark inside 1-GPU plane…"
  # Spark rejects unknown SPARK_* env keys. SPARK_ROOT is ours — never inherit it.
  local spark_py="$SPARK_ROOT/.venv/bin/python"
  unset SPARK_ROOT
  "$spark_py" -m spark >"$SPARK_LOG" 2>&1 &
  SPARK_PID=$!
  echo "$SPARK_PID" >"$LOG_DIR/spark-1gpu.pid"

  for i in $(seq 1 120); do
    if curl -fsS --max-time 2 -H "Authorization: Bearer ${CUTOVER_TOKEN}" "$GATEWAY/health/live" >/dev/null 2>&1; then
      log "Spark live after ${i}s"
      break
    fi
    sleep 1
    if [[ "$i" -eq 120 ]]; then
      log "Spark failed to live — see $SPARK_LOG"
      tail -80 "$SPARK_LOG" || true
      exit 1
    fi
  done

  if [[ -x "$UOCR_SRC/.venv/bin/python" && -d "$UOCR_MODEL_DIR" ]]; then
    log "starting Unlimited-OCR on same GPU :${OCR_PORT}…"
    (
      cd "$UOCR_SRC"
      exec .venv/bin/python -m uvicorn server:app --host 127.0.0.1 --port "$OCR_PORT"
    ) >"$OCR_LOG" 2>&1 &
    echo $! >"$LOG_DIR/ocr-1gpu.pid"
  else
    log "WARN OCR skipped (missing venv or weights) — Spark-only plane"
  fi

  # Keep gpurun allocation alive while Spark runs.
  wait "$SPARK_PID"
}

up() {
  stop_extras
  # Spark+OCR healthy on two separate gpurun jobs is NOT the 1-GPU plane.
  if spark_live && ocr_ok && ! qwen_up && one_gpu_wrapper_alive; then
    log "already on 1-GPU plane (Spark+OCR, one gpurun, no Qwen)"
    status
    exit 0
  fi

  # Kill our other GPU jobs so we can take a single card.
  # Job IDs change — kill by port/process, then any leftover qwen.
  stop_extras
  pkill -f 'python -m spark_engine' 2>/dev/null || true
  pkill -f 'python -m spark$' 2>/dev/null || true
  pkill -f "uvicorn server:app --host 127.0.0.1 --port ${OCR_PORT}" 2>/dev/null || true
  for p in 8080 8081 8082 8900 8009 "$OCR_PORT"; do
    fuser -k "${p}/tcp" 2>/dev/null || true
  done
  sleep 3

  export PATH="$LLAMA_BIN:$PATH"
  command -v llama-server >/dev/null || die "llama-server missing under $LLAMA_BIN"

  log "launching ONE gpurun -g ${GPU_COUNT} (Spark + OCR co-resident)…"
  # Re-exec this script as supervisor inside gpurun.
  nohup "$GPURUN_BIN" -g "$GPU_COUNT" env \
    PATH="$PATH" \
    SHINRAI_WS_ROOT="$ROOT" \
    SHINRAI_SPARK_HOME="$SPARK_ROOT" \
    UOCR_SRC="$UOCR_SRC" \
    UOCR_MODEL_DIR="$UOCR_MODEL_DIR" \
    MODELS_ROOT="$MODELS_ROOT" \
    SHINRAI_SPARK_TOKEN="$CUTOVER_TOKEN" \
    H200_SPARK_TOKEN_FILE="$TOKEN_FILE" \
    bash "$0" --supervisor \
    >"$SUPERVISOR_LOG" 2>&1 &
  echo $! >"$LOG_DIR/h200-1gpu-gpurun.pid"
  log "gpurun wrapper pid=$(cat "$LOG_DIR/h200-1gpu-gpurun.pid") log=$SUPERVISOR_LOG"

  for i in $(seq 1 180); do
    if spark_live; then
      log "Spark healthy after ${i}s"
      break
    fi
    sleep 2
    if [[ "$i" -eq 180 ]]; then
      die "Spark not live — see $SUPERVISOR_LOG / $SPARK_LOG"
    fi
  done

  # Enable aliases (same as B1) if not already serving.
  digest_of() {
    python3 -c "from pathlib import Path; import hashlib; print('sha256:'+hashlib.sha256(Path(r'''$1''').read_bytes()).hexdigest())"
  }
  enc() { python3 -c "import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1], safe=''))" "$1"; }
  enable_and_flip() {
    local alias="$1" digest="$2" timeout_s="${3:-900}"
    local denc code
    denc="$(enc "$digest")"
    code="$(curl -sS -o "/tmp/enable-$alias.json" -w '%{http_code}' --max-time "$timeout_s" \
      -H "Authorization: Bearer ${CUTOVER_TOKEN}" \
      -X POST "$GATEWAY/admin/models/${denc}/enable" || true)"
    log "enable $alias http=$code"
    code="$(curl -sS -o "/tmp/flip-$alias.json" -w '%{http_code}' \
      -H "Authorization: Bearer ${CUTOVER_TOKEN}" \
      -X POST "$GATEWAY/admin/aliases/${alias}/flip" \
      -H "Content-Type: application/json" \
      -d "{\"new_digest\":\"$digest\"}" || true)"
    log "flip $alias http=$code"
  }
  cd "$SPARK_ROOT"
  enable_and_flip embed "$(digest_of models/bge-m3/model.yaml)" 300 || true
  enable_and_flip rerank "$(digest_of models/bge-reranker-v2-m3/model.yaml)" 300 || true
  enable_and_flip genius "$(digest_of models/gemma-4-26b-a4b-qat/model.yaml)" 1200 || true

  for i in $(seq 1 60); do
    if ocr_ok; then
      log "OCR healthy after ${i}s"
      break
    fi
    sleep 5
  done

  status
  qwen_up && die "Qwen still up — 1-GPU plane violated" || true
  spark_live || die "Spark down after bringup"
  log "1-GPU PLANE OK (Spark±OCR, no Qwen)"
}

# Hidden internal mode
if [[ "${1:-}" == "--supervisor" ]]; then
  supervisor
  exit $?
fi

case "$MODE" in
  status) status ;;
  stop-extras) stop_extras; status ;;
  up) up ;;
esac
