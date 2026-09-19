#!/usr/bin/env bash
# H200 durable platform bring-up: pin embed/rerank, raise LLM residency to 3,
# enable genius (26B) + e4b (~4B) + warm12 (12B) simultaneously, smoke-test.
#
# !!! SUPERSEDED for Era B (2026-08-05) — DO NOT USE for product cutover !!!
# max_llm_residents>1 is founder-gated / needs a new OAD. Era B ONE-command path:
#   bash ops/h200-server-bringup.sh          # calls h200-spark-b1-bringup.sh (MAX_LLM=1)
#   bash ops/h200-spark-b1-bringup.sh        # B1 aliases genius/embed/rerank only
# This script remains for historical multi-LLM lab experiments only.
# Set SHINRAI_ALLOW_MULTI_LLM=1 to bypass the hard stop below.
#
# Usage (on H200, from repo root or via absolute path):
#   SHINRAI_ALLOW_MULTI_LLM=1 bash ops/h200-platform-bringup.sh
#
# Env overrides:
#   SPARK_ROOT, MODELS_ROOT, GATEWAY, SKIP_DOWNLOAD=1, SKIP_RESTART=1
set -euo pipefail

if [[ "${SHINRAI_ALLOW_MULTI_LLM:-0}" != "1" ]]; then
  echo "ERROR: ops/h200-platform-bringup.sh is SUPERSEDED under Era B (max_llm_residents=1)." >&2
  echo "  Use: bash ops/h200-server-bringup.sh" >&2
  echo "  Or set SHINRAI_ALLOW_MULTI_LLM=1 only for explicit multi-LLM lab work (founder/OAD)." >&2
  exit 2
fi

REPO_ROOT="${REPO_ROOT:-$HOME/ansh/shinrai/shinrai_new}"
SPARK_ROOT="${SPARK_ROOT:-$REPO_ROOT/projects/spark}"
MODELS_ROOT="${MODELS_ROOT:-$HOME/ansh/models}"
GATEWAY="${SHINRAI_SPARK_BASE_URL:-http://127.0.0.1:8900}"
ADMIN="${SPARK_ADMIN_URL:-$GATEWAY}"
SKIP_DOWNLOAD="${SKIP_DOWNLOAD:-0}"
SKIP_RESTART="${SKIP_RESTART:-0}"

cd "$SPARK_ROOT"

digest_of() {
  python3 -c "from pathlib import Path; import hashlib; print('sha256:'+hashlib.sha256(Path(r'''$1''').read_bytes()).hexdigest())"
}
enc() {
  python3 -c "import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1], safe=''))" "$1"
}

stage_symlink() {
  local dir="$1" target="$2"
  mkdir -p "$dir"
  ln -sfn "$target" "$dir/weights.gguf"
  ls -l "$dir/weights.gguf"
}

measure_and_patch_weight_bytes() {
  local yaml="$1" gguf="$2"
  local bytes
  bytes="$(python3 -c "from pathlib import Path; print(Path(r'''$gguf''').stat().st_size)")"
  python3 - "$yaml" "$bytes" <<'PY'
import pathlib, re, sys
path = pathlib.Path(sys.argv[1])
nbytes = sys.argv[2]
text = path.read_text(encoding="utf-8")
text2, n = re.subn(r"(weight_bytes:\s*)\d+", r"\g<1>" + nbytes, text, count=1)
if n != 1:
    raise SystemExit(f"failed to patch weight_bytes in {path}")
path.write_text(text2, encoding="utf-8")
print(f"patched {path} weight_bytes={nbytes}")
PY
}

echo "== stage GGUF symlinks =="
stage_symlink "$SPARK_ROOT/models/bge-m3" "$MODELS_ROOT/retrieval/bge-m3-FP16.gguf"
stage_symlink "$SPARK_ROOT/models/bge-reranker-v2-m3" "$MODELS_ROOT/retrieval/bge-reranker-v2-m3-FP16.gguf"
stage_symlink "$SPARK_ROOT/models/gemma-4-26b-a4b-qat" "$MODELS_ROOT/gemma-4-26B-A4B-it/gemma-4-26B-A4B-it-Q4_0.gguf"
stage_symlink "$SPARK_ROOT/models/gemma-4-e4b-it" "$MODELS_ROOT/gemma-4-E4B-it-Q4_K_M.gguf"

GGUF_12="${MODELS_ROOT}/gemma-4-12B-it/gemma-4-12B-it-Q4_K_M.gguf"
if [[ ! -f "$GGUF_12" ]]; then
  if [[ "$SKIP_DOWNLOAD" == "1" ]]; then
    echo "ERROR: missing $GGUF_12 and SKIP_DOWNLOAD=1"
    exit 1
  fi
  echo "== download Gemma 4 12B Q4_K_M =="
  mkdir -p "$(dirname "$GGUF_12")"
  # Campus TLS MITM (Fortinet) — curl -k. Unsloth ships lowercase filename.
  local_url="https://huggingface.co/unsloth/gemma-4-12b-it-GGUF/resolve/main/gemma-4-12b-it-Q4_K_M.gguf"
  echo "curl -L -k $local_url"
  curl -L -k --retry 5 -o "$GGUF_12" "$local_url"
  [[ -f "$GGUF_12" && $(stat -c%s "$GGUF_12") -gt 1000000000 ]] || {
    echo "ERROR: 12B download failed"; exit 1
  }
fi
stage_symlink "$SPARK_ROOT/models/gemma-4-12b-it" "$GGUF_12"
measure_and_patch_weight_bytes "$SPARK_ROOT/models/gemma-4-e4b-it/model.yaml" "$MODELS_ROOT/gemma-4-E4B-it-Q4_K_M.gguf"
measure_and_patch_weight_bytes "$SPARK_ROOT/models/gemma-4-12b-it/model.yaml" "$GGUF_12"

if [[ "$SKIP_RESTART" != "1" ]]; then
  echo "== restart Spark with multi-LLM H200 budget =="
  # Stop control plane first; then orphan engines/servers from prior run.
  pkill -f '/python -m spark_engine' 2>/dev/null || true
  pkill -f '/python -m spark$' 2>/dev/null || true
  sleep 2
  # Free ports used by prior remote llama-servers (embed/rerank/chat).
  for p in 8080 8081 8082 8083 8084 8085; do
    fuser -k "${p}/tcp" 2>/dev/null || true
  done
  sleep 1

  export SPARK_ENV=development
  export SPARK_CONFIG_DIR="$SPARK_ROOT/config"
  export SPARK_MODELS__REGISTRY_ROOT="$SPARK_ROOT/models"
  export SPARK_MODELS__REQUIRE_SIGNATURES=false
  export SPARK_MODELS__MAX_LLM_RESIDENTS=3
  export SPARK_MODELS__MAX_NON_LLM_RESIDENTS=4
  # Single H200 card (~144 GB usable). Weights sized for 26B+12B+E4B+embed+rerank.
  export SPARK_MEMORY__TOTAL_DEVICE_BYTES=144000000000
  export SPARK_MEMORY__RESERVE_BYTES=6000000000
  export SPARK_MEMORY__WEIGHTS_POOL_BYTES=50000000000
  export SPARK_MEMORY__ACTIVATION_POOL_BYTES=12000000000
  export SPARK_MEMORY__KV_POOL_BYTES=76000000000
  export SPARK_ENGINE_RESERVE_BYTES=6000000000
  export SPARK_ENGINE_KV_POOL_BYTES=76000000000
  export SPARK_ENGINE__MODE=remote
  export SPARK_ENGINE__LAUNCH=spawn
  export SPARK_ENGINE__UDS_PATH=/tmp/spark-engine-multi.sock
  # KV lease TTL tracks admission_timeout_ms; 200ms expires while queued_behind_work and sticks bulk queues.
  export SPARK_SCHEDULER__ADMISSION_TIMEOUT_MS="${SPARK_SCHEDULER__ADMISSION_TIMEOUT_MS:-120000}"
  unset CUDA_VISIBLE_DEVICES || true
  export SIL_SPARK_BASE_URL="$GATEWAY"
  GPURUN_BIN="${GPURUN_BIN:-$(command -v gpurun || true)}"
  GPU_ID="${GPU_ID:-1}"
  if [[ -z "$GPURUN_BIN" ]]; then
    echo "ERROR: gpurun required on this host (gpuaccess-gated /dev/nvidia*)"
    exit 1
  fi

  nohup "$GPURUN_BIN" -g "$GPU_ID" "$SPARK_ROOT/.venv/bin/python" -m spark \
    > /tmp/spark-multi.log 2>&1 &
  echo "spark pid $! via gpurun -g $GPU_ID"
  for i in $(seq 1 60); do
    if curl -sf "$GATEWAY/health/ready" >/dev/null 2>&1; then
      echo "gateway ready after ${i}s"
      break
    fi
    sleep 1
    if [[ "$i" -eq 60 ]]; then
      echo "ERROR: gateway not ready"; tail -n 80 /tmp/spark-multi.log || true
      exit 1
    fi
  done
fi

curl -sf "$GATEWAY/health/ready" >/dev/null || { echo "gateway not ready"; exit 1; }

enable_and_flip() {
  local alias="$1" digest="$2" timeout_s="${3:-900}"
  local denc code
  denc="$(enc "$digest")"
  echo "== enable+flip $alias =="
  code="$(curl -sS -o "/tmp/enable-$alias.json" -w '%{http_code}' \
    --max-time "$timeout_s" \
    -X POST "$ADMIN/admin/models/${denc}/enable" || true)"
  echo "  enable http=$code $(head -c 400 /tmp/enable-$alias.json || true)"
  if [[ "$code" != "200" ]]; then
    # already_resident still needs flip
    if ! grep -q already_resident "/tmp/enable-$alias.json" 2>/dev/null; then
      return 1
    fi
  fi
  code="$(curl -sS -o "/tmp/flip-$alias.json" -w '%{http_code}' \
    -X POST "$ADMIN/admin/aliases/${alias}/flip" \
    -H "Content-Type: application/json" \
    -d "{\"new_digest\":\"$digest\"}" || true)"
  echo "  flip http=$code $(cat /tmp/flip-$alias.json || true)"
  [[ "$code" == "200" ]] || return 1
}

EMBED_D="$(digest_of "$SPARK_ROOT/models/bge-m3/model.yaml")"
RERANK_D="$(digest_of "$SPARK_ROOT/models/bge-reranker-v2-m3/model.yaml")"
GENIUS_D="$(digest_of "$SPARK_ROOT/models/gemma-4-26b-a4b-qat/model.yaml")"
E4B_D="$(digest_of "$SPARK_ROOT/models/gemma-4-e4b-it/model.yaml")"
W12_D="$(digest_of "$SPARK_ROOT/models/gemma-4-12b-it/model.yaml")"

enable_and_flip embed "$EMBED_D" 300
enable_and_flip rerank "$RERANK_D" 300
enable_and_flip genius "$GENIUS_D" 1200
enable_and_flip e4b "$E4B_D" 900
enable_and_flip warm12 "$W12_D" 1200

echo "== smoke =="
bash "$REPO_ROOT/ops/h200-multi-gemma-smoke.sh"
echo "BRINGUP OK"
