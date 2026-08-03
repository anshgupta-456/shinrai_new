#!/usr/bin/env bash
# P5-M7/M8 proper close on H200 — real Gemma + embed + rerank (+ optional OCR).
#
# Null-probe / SPARK_ENGINE__MODE=local CANNOT close P5-C1. This script:
#   1. PrefLights GGUFs + llama-server + H200 memory env
#   2. Stages weights.gguf symlinks into shipped plugins
#   3. Boots Spark with ENGINE mode=remote (spawn)
#   4. Enables gemma + bge-m3 + bge-reranker-v2-m3; flips genius/embed/rerank
#   5. Runs ci_phase5_live_smoke.py --require
#   6. Optionally ci_phase5_exit_gate.py --require-live
#
# Usage (from SIL tree or with SPARK/SIL set):
#   export SPARKGATE_MODEL_GGUF=$HOME/ansh/models/gemma-4-26B-A4B-it/gemma-4-26B-A4B-it-Q4_0.gguf
#   export SPARKGATE_EMBEDDING_GGUF=$HOME/ansh/models/retrieval/bge-m3-FP16.gguf
#   export SPARKGATE_RERANK_GGUF=$HOME/ansh/models/retrieval/bge-reranker-v2-m3-FP16.gguf
#   export SPARKGATE_LLAMA_SERVER=$HOME/ansh/llama.cpp/build/bin/llama-server
#   # optional C3 (Unlimited-OCR compose :9011, or contract):
#   # export SIL_PRODUCT_OCR_URL=http://127.0.0.1:9011/v1/parse
#   # export SIL_PRODUCT_OCR_FIXTURE=$SIL_ROOT/testdata/ocr/p5_c3_fixture.png
#   # standalone C3: python scripts/ci_phase5_c3_product_ocr.py
#   bash scripts/ci_phase5_h200_proper_close.sh
#
# Exit: 0 on C1+C2 (and C3 if OCR URL set); non-zero otherwise.
set -euo pipefail

SIL_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SPARK_ROOT="${SPARK:-${SPARK_ROOT:-$SIL_ROOT/../../spark}}"
SPARK_ROOT="$(cd "$SPARK_ROOT" && pwd)"
EVIDENCE="${SIL_PHASE5_LIVE_EVIDENCE_PATH:-/tmp/p5-live-proper.json}"
ADMIN="${SPARK_ADMIN_URL:-http://127.0.0.1:8900}"
GATEWAY="${SIL_SPARK_BASE_URL:-http://127.0.0.1:8900}"
# Keep a dated copy so a later re-smoke cannot silently erase a green close.
EVIDENCE_BAK="${EVIDENCE}.ok"

die() {
  echo "ci_phase5_h200_proper_close FAIL: $*" >&2
  if [[ -f /tmp/spark-p5-proper.log ]]; then
    echo "---- /tmp/spark-p5-proper.log (last 80 lines) ----" >&2
    tail -n 80 /tmp/spark-p5-proper.log >&2 || true
    echo "---- end log ----" >&2
  fi
  exit 1
}
need_file() { [[ -f "$1" ]] || die "missing file: $1"; }
need_cmd() { command -v "$1" >/dev/null || die "missing command: $1"; }

# Interpreter that can import spark. Prefer SPARK_PYTHON, then the active shell
# (conda `(spark)`), then a healthy .venv — never a stale .venv that cannot import.
resolve_py() {
  local cand
  if [[ -n "${SPARK_PYTHON:-}" ]]; then
    cand="$SPARK_PYTHON"
    "$cand" -c "import spark" 2>/dev/null || die "SPARK_PYTHON cannot import spark: $cand"
    echo "$cand"
    return
  fi
  if command -v python >/dev/null && python -c "import spark" 2>/dev/null; then
    command -v python
    return
  fi
  if command -v python3 >/dev/null && python3 -c "import spark" 2>/dev/null; then
    command -v python3
    return
  fi
  if [[ -x "$SPARK_ROOT/.venv/bin/python" ]] && \
     "$SPARK_ROOT/.venv/bin/python" -c "import spark" 2>/dev/null; then
    echo "$SPARK_ROOT/.venv/bin/python"
    return
  fi
  die "no python can import spark (activate conda spark env or: cd \$SPARK && uv sync)"
}

need_file "${SPARKGATE_MODEL_GGUF:?set SPARKGATE_MODEL_GGUF}"
need_file "${SPARKGATE_EMBEDDING_GGUF:?set SPARKGATE_EMBEDDING_GGUF}"
need_file "${SPARKGATE_RERANK_GGUF:?set SPARKGATE_RERANK_GGUF}"
need_file "${SPARKGATE_LLAMA_SERVER:?set SPARKGATE_LLAMA_SERVER}"
need_cmd curl
need_cmd python3

# H200 discrete-card budgets (base.toml "ANOTHER DEVICE" block). development.toml
# alone is an 8 GiB laptop profile — gemma cannot admit there.
export SPARK_MEMORY__TOTAL_DEVICE_BYTES="${SPARK_MEMORY__TOTAL_DEVICE_BYTES:-144000000000}"
export SPARK_MEMORY__RESERVE_BYTES="${SPARK_MEMORY__RESERVE_BYTES:-6000000000}"
export SPARK_MEMORY__WEIGHTS_POOL_BYTES="${SPARK_MEMORY__WEIGHTS_POOL_BYTES:-29500000000}"
export SPARK_MEMORY__ACTIVATION_POOL_BYTES="${SPARK_MEMORY__ACTIVATION_POOL_BYTES:-12000000000}"
export SPARK_MEMORY__KV_POOL_BYTES="${SPARK_MEMORY__KV_POOL_BYTES:-90000000000}"
export SPARK_ENGINE_RESERVE_BYTES="${SPARK_ENGINE_RESERVE_BYTES:-6000000000}"
export SPARK_ENGINE_KV_POOL_BYTES="${SPARK_ENGINE_KV_POOL_BYTES:-90000000000}"

stage_weights() {
  local plugin="$1" gguf="$2"
  local dir="$SPARK_ROOT/models/$plugin"
  [[ -d "$dir" ]] || die "plugin missing: $dir"
  ln -sfn "$gguf" "$dir/weights.gguf"
  echo "  staged $plugin/weights.gguf -> $gguf"
  # Development: require_signatures=false still requires entry.signed for enable.
  # AcceptUnsigned treats any on-disk .minisig as verified; real minisign is for production.
  # Must exist BEFORE spark boots (registry scan is once at start).
  if [[ "${SPARK_MODELS__REQUIRE_SIGNATURES:-false}" != "true" ]]; then
    printf 'dev-placeholder\n' > "$dir/model.yaml.minisig"
    echo "  staged $plugin/model.yaml.minisig (AcceptUnsigned placeholder)"
  fi
}

echo "== stage GGUF symlinks =="
stage_weights "gemma-4-26b-a4b-qat" "$SPARKGATE_MODEL_GGUF"
stage_weights "bge-m3" "$SPARKGATE_EMBEDDING_GGUF"
stage_weights "bge-reranker-v2-m3" "$SPARKGATE_RERANK_GGUF"

digest_of() {
  python3 -c "from pathlib import Path; import hashlib; print('sha256:'+hashlib.sha256(Path(r'''$1''').read_bytes()).hexdigest())"
}

enc() {
  python3 -c "import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1], safe=''))" "$1"
}

GENIUS_D="$(digest_of "$SPARK_ROOT/models/gemma-4-26b-a4b-qat/model.yaml")"
EMBED_D="$(digest_of "$SPARK_ROOT/models/bge-m3/model.yaml")"
RERANK_D="$(digest_of "$SPARK_ROOT/models/bge-reranker-v2-m3/model.yaml")"
echo "  genius_digest=$GENIUS_D"
echo "  embed_digest=$EMBED_D"
echo "  rerank_digest=$RERANK_D"

export PATH="$(dirname "$SPARKGATE_LLAMA_SERVER"):${PATH}"
export SPARK_ENV=development
export SPARK_CONFIG_DIR="$SPARK_ROOT/config"
export SPARK_MODELS__REGISTRY_ROOT="$SPARK_ROOT/models"
export SPARK_MODELS__REQUIRE_SIGNATURES=false
export SPARK_ENGINE__MODE=remote
export SPARK_ENGINE__LAUNCH=spawn
export SPARK_ENGINE__UDS_PATH="${SPARK_ENGINE__UDS_PATH:-/tmp/spark-engine-p5.sock}"

echo "== stop prior spark (best-effort) =="
pkill -f 'python -m spark' 2>/dev/null || true
pkill -f 'python -m spark_engine' 2>/dev/null || true
sleep 2
rm -f "$SPARK_ENGINE__UDS_PATH"

cd "$SPARK_ROOT"
PY="$(resolve_py)"
echo "== interpreter: $PY =="
"$PY" -c "import spark, spark_engine; print('  imports ok')" || die "spark / spark_engine import failed"

# REMOTE mode probes NVML in the engine child. On this H200 box that usually means
# an allocation via gpurun. If the operator already wrapped this script in gpurun,
# do not nest a second allocation (it can land on a different GPU).
GPURUN=()
if [[ -n "${NVIDIA_VISIBLE_DEVICES:-}" ]] || [[ -n "${GPURUN_JOB_ID:-}" ]]; then
  echo "== GPU: already allocated (NVIDIA_VISIBLE_DEVICES=${NVIDIA_VISIBLE_DEVICES:-unset}) =="
elif command -v gpurun >/dev/null 2>&1; then
  GPURUN=(gpurun -g "${SPARK_GPURUN_GPUS:-1}")
  echo "== GPU wrapper: ${GPURUN[*]} =="
elif command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1; then
  echo "== GPU: nvidia-smi visible (no gpurun) =="
  nvidia-smi -L | head -n 3 || true
else
  die "no GPU visible (nvidia-smi failed and gpurun missing). On H200: gpurun -g 1 bash scripts/ci_phase5_h200_proper_close.sh"
fi

echo "== boot Spark REMOTE (logs: /tmp/spark-p5-proper.log) =="
# shellcheck disable=SC2086
nohup "${GPURUN[@]}" "$PY" -m spark > /tmp/spark-p5-proper.log 2>&1 &
SPARK_PID=$!
echo "  pid=$SPARK_PID"

for i in $(seq 1 90); do
  if curl -sf "$GATEWAY/health/live" >/dev/null 2>&1; then
    echo "  live ok (${i}s)"
    break
  fi
  if ! kill -0 "$SPARK_PID" 2>/dev/null; then
    die "spark exited early (pid=$SPARK_PID)"
  fi
  sleep 1
  if [[ "$i" -eq 90 ]]; then
    die "spark never became live after 90s"
  fi
done

# Reject boot that is still LOCAL (NullRunner) — proper close cannot proceed.
# (Admin /admin/engine only reports supervisor state; mode is env-enforced above.)

enable_and_flip() {
  local alias="$1" digest="$2" timeout_s="${3:-600}"
  local denc
  denc="$(enc "$digest")"
  echo "== enable $alias ($digest) =="
  # Gemma load can take minutes.
  local code
  code="$(curl -sS -o /tmp/p5-enable-$alias.json -w '%{http_code}' \
    --max-time "$timeout_s" \
    -X POST "$ADMIN/admin/models/${denc}/enable" || true)"
  echo "  enable http=$code body=$(head -c 400 /tmp/p5-enable-$alias.json || true)"
  [[ "$code" == "200" ]] || die "enable $alias failed http=$code"
  code="$(curl -sS -o /tmp/p5-flip-$alias.json -w '%{http_code}' \
    -X POST "$ADMIN/admin/aliases/${alias}/flip" \
    -H "Content-Type: application/json" \
    -d "{\"new_digest\":\"$digest\"}" || true)"
  echo "  flip http=$code body=$(cat /tmp/p5-flip-$alias.json || true)"
  [[ "$code" == "200" ]] || die "flip $alias failed http=$code"
}

# Auxiliaries first (smaller), then genius (long load).
enable_and_flip embed "$EMBED_D" 300
enable_and_flip rerank "$RERANK_D" 300
enable_and_flip genius "$GENIUS_D" 1200

echo "== live smoke --require =="
cd "$SIL_ROOT"
export SIL_SPARK_BASE_URL="$GATEWAY"
export SIL_PHASE5_LIVE_EVIDENCE_PATH="$EVIDENCE"
# Genius first-token + embed/rerank can exceed the client default 30s under GPU contention.
export SIL_SPARK_TIMEOUT_S="${SIL_SPARK_TIMEOUT_S:-300}"
if [[ -x "$SIL_ROOT/.venv/bin/python" ]]; then
  SIL_PY="$SIL_ROOT/.venv/bin/python"
else
  SIL_PY=python3
fi
set +e
$SIL_PY scripts/ci_phase5_live_smoke.py --out "$EVIDENCE" --require --json | tee /tmp/p5-live-proper.out
SMOKE_RC=${PIPESTATUS[0]}
set -e
[[ "$SMOKE_RC" -eq 0 ]] || die "live smoke --require failed rc=$SMOKE_RC (see $EVIDENCE)"
cp -f "$EVIDENCE" "$EVIDENCE_BAK"
echo "  evidence saved: $EVIDENCE (+ bak $EVIDENCE_BAK)"

# If OCR URL set, require C3 in the evidence JSON.
if [[ -n "${SIL_PRODUCT_OCR_URL:-}" ]]; then
  python3 - <<'PY'
import json, os, sys
p = os.environ["SIL_PHASE5_LIVE_EVIDENCE_PATH"]
r = json.loads(open(p, encoding="utf-8").read())
if not r.get("c3_product_ocr_ok"):
    print("C3 FAIL: SIL_PRODUCT_OCR_URL set but c3_product_ocr_ok=false", file=sys.stderr)
    sys.exit(1)
print("C3 PASS")
PY
fi

echo "== exit gate --require-live =="
set +e
$SIL_PY scripts/ci_phase5_exit_gate.py --require-live --json | tee /tmp/p5-exit-proper.out
GATE_RC=${PIPESTATUS[0]}
set -e
[[ "$GATE_RC" -eq 0 ]] || die "exit gate --require-live failed rc=$GATE_RC"

echo "ci_phase5_h200_proper_close PASS evidence=$EVIDENCE"
echo "== hygiene: remove AcceptUnsigned placeholders (CPU gates forbid committed .minisig) =="
rm -f "$SPARK_ROOT"/models/*/model.yaml.minisig
echo "  removed models/*/model.yaml.minisig"
