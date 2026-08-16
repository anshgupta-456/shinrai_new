#!/usr/bin/env bash
# H200 Spark bring-up per binding architecture (feasibility B1 / Arch Rev §7):
#   - ONE LLM resident: genius (Gemma 4 26B-A4B QAT)
#   - Auxiliaries pinned: embed (bge-m3) + rerank (bge-reranker-v2-m3)
#   - GPU access via gpurun (campus /dev/nvidia* is gpuaccess-gated)
#   - Clients use aliases only; admin enable → alias flip
#
# Co-resident 4B+12B+26B is SUPERSEDED (spark-future-roadmap §6). Do not enable
# e4b/warm12 here without a new OAD + raised max_llm_residents.
#
# Usage on H200:
#   bash ops/h200-spark-b1-bringup.sh
set -euo pipefail

SPARK_ROOT="${SPARK_ROOT:-$HOME/ansh/shinrai/shinrai_new/projects/spark}"
MODELS_ROOT="${MODELS_ROOT:-$HOME/ansh/models}"
GATEWAY="${SHINRAI_SPARK_BASE_URL:-http://127.0.0.1:8900}"
GPU_ID="${GPU_ID:-1}"
GPURUN_BIN="${GPURUN_BIN:-$(command -v gpurun || true)}"
cd "$SPARK_ROOT"

if [[ -z "$GPURUN_BIN" ]]; then
  echo "ERROR: gpurun required (NVML NoPermission outside gpu-broker allocation)"
  exit 1
fi

echo "== stage GGUF symlinks =="
ln -sfn "$MODELS_ROOT/retrieval/bge-m3-FP16.gguf" models/bge-m3/weights.gguf
ln -sfn "$MODELS_ROOT/retrieval/bge-reranker-v2-m3-FP16.gguf" models/bge-reranker-v2-m3/weights.gguf
ln -sfn "$MODELS_ROOT/gemma-4-26B-A4B-it/gemma-4-26B-A4B-it-Q4_0.gguf" models/gemma-4-26b-a4b-qat/weights.gguf
ls -l models/bge-m3/weights.gguf models/bge-reranker-v2-m3/weights.gguf models/gemma-4-26b-a4b-qat/weights.gguf

# Dev-only: AcceptUnsigned still needs a signature *file* present; missing .minisig
# admits with signed=False and enable() refuses unsigned. Do not commit these.
# (docs/implementation/spark-phase2-3-4-testing.md)
echo "== stage dummy .minisig for AcceptUnsigned (REQUIRE_SIGNATURES=false) =="
for m in bge-m3 bge-reranker-v2-m3 gemma-4-26b-a4b-qat; do
  printf 'dummy\n' > "models/${m}/model.yaml.minisig"
done
# Optional Factory VLM plugin (warm auxiliary) — only if operator already staged the dir.
if [[ -f models/qwen35-9b-vision/model.yaml ]]; then
  printf 'dummy\n' > models/qwen35-9b-vision/model.yaml.minisig
fi
# Stage Gemma 12B Spark plugin when QAT weights exist (does not enable / raise residents).
REPO_ROOT="$(cd "$SPARK_ROOT/../.." && pwd)"
if [[ -f "$REPO_ROOT/ops/h200-stage-gemma12b-for-spark.sh" ]]; then
  bash "$REPO_ROOT/ops/h200-stage-gemma12b-for-spark.sh" \
    || echo "WARN: gemma12b Spark stage skipped"
elif [[ -f models/gemma-4-12b-it/model.yaml ]]; then
  printf 'dummy\n' > models/gemma-4-12b-it/model.yaml.minisig
fi

echo "== stop prior spark / orphan engines =="
pkill -f 'python -m spark_engine' 2>/dev/null || true
pkill -f 'python -m spark' 2>/dev/null || true
sleep 3
for p in 8080 8081 8082 8083 8084 8085; do
  fuser -k "${p}/tcp" 2>/dev/null || true
done
sleep 2

# H200 discrete-card budget from projects/spark/config/base.toml "ANOTHER DEVICE"
# (measured ~150.1 GB; 144 GB usable after CUDA ctx). Weights sized for B1:
# genius ~14.6G + embed ~1.2G + rerank ~1.2G ≈ 17G inside 29.5G pool.
export SPARK_ENV=development
export SPARK_CONFIG_DIR="$SPARK_ROOT/config"
export SPARK_MODELS__REGISTRY_ROOT="$SPARK_ROOT/models"
export SPARK_MODELS__REQUIRE_SIGNATURES=false
export SPARK_MODELS__MAX_LLM_RESIDENTS=1
export SPARK_MODELS__MAX_NON_LLM_RESIDENTS=4
export SPARK_MEMORY__TOTAL_DEVICE_BYTES=144000000000
export SPARK_MEMORY__RESERVE_BYTES=6000000000
export SPARK_MEMORY__WEIGHTS_POOL_BYTES=29500000000
export SPARK_MEMORY__ACTIVATION_POOL_BYTES=12000000000
export SPARK_MEMORY__KV_POOL_BYTES=90000000000
export SPARK_ENGINE_RESERVE_BYTES=6000000000
export SPARK_ENGINE_KV_POOL_BYTES=90000000000
export SPARK_ENGINE__MODE=remote
export SPARK_ENGINE__LAUNCH=spawn
export SPARK_ENGINE__UDS_PATH=/tmp/spark-engine-b1.sock
# B2 observability — Prometheus scrape even under SPARK_ENV=development
export SPARK_OBSERVABILITY__METRICS_ENABLED=true
# KV lease TTL tracks admission_timeout_ms; 200ms expires while queued_behind_work and sticks bulk queues.
export SPARK_SCHEDULER__ADMISSION_TIMEOUT_MS="${SPARK_SCHEDULER__ADMISSION_TIMEOUT_MS:-120000}"
unset CUDA_VISIBLE_DEVICES || true
export SIL_SPARK_BASE_URL="$GATEWAY"

# Token identity (closes fake-mode cutover gap). Lab-only file — never commit.
# Disable with H200_SPARK_TOKEN_IDENTITY=0 to keep development.toml fake identity.
# NOTE: do not use SPARK_* for this flag — Spark rejects unknown SPARK_ config keys.
H200_SPARK_TOKEN_IDENTITY="${H200_SPARK_TOKEN_IDENTITY:-1}"
TOKEN_FILE="${H200_SPARK_TOKEN_FILE:-$HOME/.shinrai/spark-dev-tokens.txt}"
CUTOVER_TOKEN="${SHINRAI_SPARK_TOKEN:?set SHINRAI_SPARK_TOKEN in the environment}"
CUTOVER_TENANT="${H200_SPARK_CUTOVER_TENANT:-dev-tenant}"
if [[ "$H200_SPARK_TOKEN_IDENTITY" == "1" ]]; then
  mkdir -p "$(dirname "$TOKEN_FILE")"
  printf '%s:%s\n' "$CUTOVER_TOKEN" "$CUTOVER_TENANT" >"$TOKEN_FILE"
  chmod 600 "$TOKEN_FILE" || true
  export SPARK_SECURITY__IDENTITY_MODE=token
  export SPARK_SECURITY__TOKEN_FILE="$TOKEN_FILE"
  export SHINRAI_SPARK_TOKEN="$CUTOVER_TOKEN"
  echo "== Spark identity_mode=token file=$TOKEN_FILE tenant=$CUTOVER_TENANT =="
else
  unset SPARK_SECURITY__IDENTITY_MODE SPARK_SECURITY__TOKEN_FILE || true
  echo "== Spark identity_mode=fake (H200_SPARK_TOKEN_IDENTITY=0) =="
fi

# plugins/args.py emits bare `llama-server`; PATH must include the H200 build.
LLAMA_BIN="${LLAMA_BIN:-$HOME/ansh/llama.cpp/build/bin}"
export PATH="$LLAMA_BIN:$PATH"
command -v llama-server >/dev/null || {
  echo "ERROR: llama-server not found (expected under $LLAMA_BIN)"
  exit 1
}

echo "== start spark under gpurun -g $GPU_ID =="
# gpurun must inherit PATH so spawned spark_engine can exec llama-server.
# Pass identity env explicitly so a nested env(1) cannot drop them.
nohup "$GPURUN_BIN" -g "$GPU_ID" env PATH="$PATH" \
  SPARK_ENV="$SPARK_ENV" \
  SPARK_CONFIG_DIR="$SPARK_CONFIG_DIR" \
  SPARK_MODELS__REGISTRY_ROOT="$SPARK_MODELS__REGISTRY_ROOT" \
  SPARK_MODELS__REQUIRE_SIGNATURES="$SPARK_MODELS__REQUIRE_SIGNATURES" \
  SPARK_MODELS__MAX_LLM_RESIDENTS="$SPARK_MODELS__MAX_LLM_RESIDENTS" \
  SPARK_MODELS__MAX_NON_LLM_RESIDENTS="$SPARK_MODELS__MAX_NON_LLM_RESIDENTS" \
  SPARK_MEMORY__TOTAL_DEVICE_BYTES="$SPARK_MEMORY__TOTAL_DEVICE_BYTES" \
  SPARK_MEMORY__RESERVE_BYTES="$SPARK_MEMORY__RESERVE_BYTES" \
  SPARK_MEMORY__WEIGHTS_POOL_BYTES="$SPARK_MEMORY__WEIGHTS_POOL_BYTES" \
  SPARK_MEMORY__ACTIVATION_POOL_BYTES="$SPARK_MEMORY__ACTIVATION_POOL_BYTES" \
  SPARK_MEMORY__KV_POOL_BYTES="$SPARK_MEMORY__KV_POOL_BYTES" \
  SPARK_ENGINE_RESERVE_BYTES="$SPARK_ENGINE_RESERVE_BYTES" \
  SPARK_ENGINE_KV_POOL_BYTES="$SPARK_ENGINE_KV_POOL_BYTES" \
  SPARK_ENGINE__MODE="$SPARK_ENGINE__MODE" \
  SPARK_ENGINE__LAUNCH="$SPARK_ENGINE__LAUNCH" \
  SPARK_ENGINE__UDS_PATH="$SPARK_ENGINE__UDS_PATH" \
  SPARK_SCHEDULER__ADMISSION_TIMEOUT_MS="$SPARK_SCHEDULER__ADMISSION_TIMEOUT_MS" \
  SPARK_OBSERVABILITY__METRICS_ENABLED="${SPARK_OBSERVABILITY__METRICS_ENABLED:-true}" \
  ${SPARK_SECURITY__IDENTITY_MODE:+SPARK_SECURITY__IDENTITY_MODE="$SPARK_SECURITY__IDENTITY_MODE"} \
  ${SPARK_SECURITY__TOKEN_FILE:+SPARK_SECURITY__TOKEN_FILE="$SPARK_SECURITY__TOKEN_FILE"} \
  "$SPARK_ROOT/.venv/bin/python" -m spark \
  > /tmp/spark-b1.log 2>&1 &
echo "spark_pid=$!"

AUTH_HDR=()
if [[ -n "${SHINRAI_SPARK_TOKEN:-}" ]]; then
  AUTH_HDR=(-H "Authorization: Bearer ${SHINRAI_SPARK_TOKEN}")
fi

# /health/ready stays NOT_READY until ≥1 model can_serve — wait for live + engine.
# Under identity_mode=token, even /health/* requires Bearer.
for i in $(seq 1 120); do
  if curl -sf "${AUTH_HDR[@]}" "$GATEWAY/health/live" >/dev/null; then
    echo "gateway live after ${i}s"
    break
  fi
  sleep 1
  if [[ "$i" -eq 120 ]]; then
    echo "ERROR: gateway not live"
    tail -n 120 /tmp/spark-b1.log || true
    exit 1
  fi
done

digest_of() {
  python3 -c "from pathlib import Path; import hashlib; print('sha256:'+hashlib.sha256(Path(r'''$1''').read_bytes()).hexdigest())"
}
enc() {
  python3 -c "import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1], safe=''))" "$1"
}
enable_and_flip() {
  local alias="$1" digest="$2" timeout_s="${3:-900}"
  local denc code
  denc="$(enc "$digest")"
  echo "== enable+flip $alias =="
  code="$(curl -sS -o "/tmp/enable-$alias.json" -w '%{http_code}' \
    --max-time "$timeout_s" \
    "${AUTH_HDR[@]}" \
    -X POST "$GATEWAY/admin/models/${denc}/enable" || true)"
  echo "  enable http=$code $(head -c 400 /tmp/enable-$alias.json || true)"
  if [[ "$code" != "200" ]] && ! grep -q already_resident "/tmp/enable-$alias.json" 2>/dev/null; then
    return 1
  fi
  code="$(curl -sS -o "/tmp/flip-$alias.json" -w '%{http_code}' \
    "${AUTH_HDR[@]}" \
    -X POST "$GATEWAY/admin/aliases/${alias}/flip" \
    -H "Content-Type: application/json" \
    -d "{\"new_digest\":\"$digest\"}" || true)"
  echo "  flip http=$code $(cat /tmp/flip-$alias.json || true)"
  [[ "$code" == "200" ]]
}

# Order: auxiliaries first (cheap), then pinned genius.
enable_and_flip embed "$(digest_of models/bge-m3/model.yaml)" 300
enable_and_flip rerank "$(digest_of models/bge-reranker-v2-m3/model.yaml)" 300
enable_and_flip genius "$(digest_of models/gemma-4-26b-a4b-qat/model.yaml)" 1200

echo "== architecture smoke =="
bash "${REPO_ROOT:-$HOME/ansh/shinrai/shinrai_new}/ops/h200-platform-live-cutover-smoke.sh"

TOPO="${SPARK_ROOT}/config/inference-topology.json"
if [[ -f "$TOPO" ]]; then
  echo "== inference topology (binding) =="
  echo "  server B1: genius + embed + rerank (max_llm_residents=1)"
  echo "  product OCR: set SIL_PRODUCT_OCR_URL → Unlimited-OCR /v1/parse (NOT Spark /v1/ocr)"
  echo "  ASR: set SHINRAI_ASR_URL when meetings audio is needed"
  echo "  local laptop: MCP broker + state only — no required OCR/LLM weights"
  echo "  see: docs/implementation/inference-topology-server-local.md"
fi

echo "B1 BRINGUP OK"
