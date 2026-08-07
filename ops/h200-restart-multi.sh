#!/usr/bin/env bash
# Restart Spark on H200 with multi-LLM residency (26B+12B+E4B). Does not download.
#
# !!! SUPERSEDED for Era B (2026-08-05) — DO NOT USE for product cutover !!!
# Use bash ops/h200-spark-b1-bringup.sh (max_llm_residents=1).
# Set SHINRAI_ALLOW_MULTI_LLM=1 to bypass the hard stop (lab/OAD only).
set -euo pipefail

if [[ "${SHINRAI_ALLOW_MULTI_LLM:-0}" != "1" ]]; then
  echo "ERROR: ops/h200-restart-multi.sh is SUPERSEDED under Era B (max_llm_residents=1)." >&2
  echo "  Use: bash ops/h200-spark-b1-bringup.sh" >&2
  echo "  Or set SHINRAI_ALLOW_MULTI_LLM=1 only for explicit multi-LLM lab work (founder/OAD)." >&2
  exit 2
fi

SPARK_ROOT="${SPARK_ROOT:-$HOME/ansh/shinrai/shinrai_new/projects/spark}"
MODELS_ROOT="${MODELS_ROOT:-$HOME/ansh/models}"
GATEWAY="${SHINRAI_SPARK_BASE_URL:-http://127.0.0.1:8900}"
cd "$SPARK_ROOT"

ln -sfn "$MODELS_ROOT/retrieval/bge-m3-FP16.gguf" models/bge-m3/weights.gguf
ln -sfn "$MODELS_ROOT/retrieval/bge-reranker-v2-m3-FP16.gguf" models/bge-reranker-v2-m3/weights.gguf
ln -sfn "$MODELS_ROOT/gemma-4-26B-A4B-it/gemma-4-26B-A4B-it-Q4_0.gguf" models/gemma-4-26b-a4b-qat/weights.gguf
ln -sfn "$MODELS_ROOT/gemma-4-E4B-it-Q4_K_M.gguf" models/gemma-4-e4b-it/weights.gguf

GGUF_12="$MODELS_ROOT/gemma-4-12B-it/gemma-4-12B-it-Q4_K_M.gguf"
if [[ -f "$GGUF_12" && $(stat -c%s "$GGUF_12") -gt 1000000000 ]]; then
  ln -sfn "$GGUF_12" models/gemma-4-12b-it/weights.gguf
  HAVE_12=1
else
  HAVE_12=0
  echo "WARN: 12B GGUF not ready yet at $GGUF_12"
fi

python3 - <<'PY'
from pathlib import Path
import re
pairs = [
    (Path.home()/"ansh/models/gemma-4-E4B-it-Q4_K_M.gguf",
     Path.home()/"ansh/shinrai/shinrai_new/projects/spark/models/gemma-4-e4b-it/model.yaml"),
]
gguf12 = Path.home()/"ansh/models/gemma-4-12B-it/gemma-4-12B-it-Q4_K_M.gguf"
if gguf12.exists() and gguf12.stat().st_size > 1_000_000_000:
    pairs.append((gguf12, Path.home()/"ansh/shinrai/shinrai_new/projects/spark/models/gemma-4-12b-it/model.yaml"))
for gguf, yaml in pairs:
    n = str(gguf.stat().st_size)
    t = yaml.read_text(encoding="utf-8")
    t2, c = re.subn(r"(weight_bytes:\s*)\d+", r"\g<1>" + n, t, count=1)
    assert c == 1, yaml
    yaml.write_text(t2, encoding="utf-8")
    print("patched", yaml.name, n)
PY

echo "== stop old spark =="
pkill -f 'python -m spark_engine' 2>/dev/null || true
pkill -f 'python -m spark' 2>/dev/null || true
sleep 3
for p in 8080 8081 8082 8083 8084 8085; do
  fuser -k "${p}/tcp" 2>/dev/null || true
done
sleep 2

# H200 campus GPUs are group-gated (gpuaccess). This account reaches them via gpurun.
GPURUN_BIN="${GPURUN_BIN:-$(command -v gpurun || true)}"
GPU_ID="${GPU_ID:-1}"
if [[ -z "$GPURUN_BIN" ]]; then
  echo "ERROR: gpurun not found; cannot open /dev/nvidia* without gpuaccess group"
  exit 1
fi

export SPARK_ENV=development
export SPARK_CONFIG_DIR="$SPARK_ROOT/config"
export SPARK_MODELS__REGISTRY_ROOT="$SPARK_ROOT/models"
export SPARK_MODELS__REQUIRE_SIGNATURES=false
export SPARK_MODELS__MAX_LLM_RESIDENTS=3
export SPARK_MODELS__MAX_NON_LLM_RESIDENTS=4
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
# gpurun maps the leased device; leave CUDA_VISIBLE_DEVICES to the broker.
unset CUDA_VISIBLE_DEVICES || true
export SIL_SPARK_BASE_URL="$GATEWAY"

# Keep spark under gpurun so NVML + /dev/nvidia* stay permitted for the whole tree
# (spark_engine spawn + llama-server children inherit the broker session).
nohup "$GPURUN_BIN" -g "$GPU_ID" "$SPARK_ROOT/.venv/bin/python" -m spark \
  > /tmp/spark-multi.log 2>&1 &
echo "spark_pid=$! gpurun_gpu=$GPU_ID"
for i in $(seq 1 90); do
  if curl -sf "$GATEWAY/health/ready" >/dev/null; then
    echo "ready after ${i}s"
    break
  fi
  sleep 1
  if [[ "$i" -eq 90 ]]; then
    echo "ERROR gateway not ready"
    tail -n 100 /tmp/spark-multi.log || true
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
  code="$(curl -sS -o "/tmp/enable-$alias.json" -w '%{http_code}' --max-time "$timeout_s" -X POST "$GATEWAY/admin/models/${denc}/enable" || true)"
  echo "  enable http=$code $(head -c 400 /tmp/enable-$alias.json || true)"
  if [[ "$code" != "200" ]] && ! grep -q already_resident "/tmp/enable-$alias.json" 2>/dev/null; then
    return 1
  fi
  code="$(curl -sS -o "/tmp/flip-$alias.json" -w '%{http_code}' -X POST "$GATEWAY/admin/aliases/${alias}/flip" -H "Content-Type: application/json" -d "{\"new_digest\":\"$digest\"}" || true)"
  echo "  flip http=$code $(cat /tmp/flip-$alias.json || true)"
  [[ "$code" == "200" ]]
}

enable_and_flip embed "$(digest_of models/bge-m3/model.yaml)" 300
enable_and_flip rerank "$(digest_of models/bge-reranker-v2-m3/model.yaml)" 300
enable_and_flip genius "$(digest_of models/gemma-4-26b-a4b-qat/model.yaml)" 1200
enable_and_flip e4b "$(digest_of models/gemma-4-e4b-it/model.yaml)" 900
if [[ "$HAVE_12" == "1" ]]; then
  enable_and_flip warm12 "$(digest_of models/gemma-4-12b-it/model.yaml)" 1200
fi
echo "RESTART+ENABLE DONE have12=$HAVE_12"
