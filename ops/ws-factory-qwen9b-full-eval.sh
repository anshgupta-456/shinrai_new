#!/usr/bin/env bash
# ws-factory-qwen9b-full-eval.sh — end-to-end Qwen3.5-9B eval across all factory tiers.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Tiers:
#   handwritten-sketch  14 synthetic handwritten PNGs (local corpus)
#   easy / standard / complex  client AIテストデータ PDFs (68 files)
#
# Each sample: upload → Fugu pipeline (OCR/doc markdown → Conductor plan → Worker VLM →
# 26B QA) → SketchIR → verify → OpenSCAD/STEP when ready.
#
# Usage (WS as dev):
#   bash ops/ws-factory-qwen9b-full-eval.sh           # full run
#   bash ops/ws-factory-qwen9b-full-eval.sh --limit 2 # smoke subset per tier
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
PRODUCT_ENV="${SHINRAI_PRODUCT_ENV:-/home/dev/.shinrai/product.env}"
DATASET="${FACTORY_AI_TEST_DATASET:-/mnt/e/ai/datasets/factory/ai-test-data}"
SKETCH_DATASET="${FACTORY_SKETCH_DATASET:-$REPO/projects/shinrai/factory/eval/corpus/handwritten-sketch}"
WORK_DIR="${FACTORY_QWEN9B_EVAL_DIR:-/mnt/e/ai/datasets/factory/qwen9b-eval-$(date +%Y%m%d-%H%M)}"
LIMIT="${FACTORY_EVAL_LIMIT:-0}"
GATE="${FACTORY_EVAL_GATE:-api}"
LOG="${HOME}/.shinrai/qwen9b-full-eval.log"

log() { printf '[qwen9b-eval] %s\n' "$*" | tee -a "$LOG"; }
die() { log "ERROR: $*"; exit 1; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --limit) LIMIT="$2"; shift 2 ;;
    --work-dir) WORK_DIR="$2"; shift 2 ;;
    --gate) GATE="$2"; shift 2 ;;
    *) die "unknown arg: $1" ;;
  esac
done

mkdir -p "$WORK_DIR" "$(dirname "$LOG")"

# Ensure factory uses qwen9b vision worker
if grep -q '^FACTORY_VISION_BACKEND=' "$PRODUCT_ENV" 2>/dev/null; then
  sed -i 's/^FACTORY_VISION_BACKEND=.*/FACTORY_VISION_BACKEND=qwen9b/' "$PRODUCT_ENV"
else
  echo 'FACTORY_VISION_BACKEND=qwen9b' >>"$PRODUCT_ENV"
fi
grep -q '^FACTORY_WORKER_DEFAULT=' "$PRODUCT_ENV" 2>/dev/null || echo 'FACTORY_WORKER_DEFAULT=qwen9b' >>"$PRODUCT_ENV"
if grep -q '^FACTORY_DOC_LANE=' "$PRODUCT_ENV" 2>/dev/null; then
  sed -i 's/^FACTORY_DOC_LANE=.*/FACTORY_DOC_LANE=pixelrag/' "$PRODUCT_ENV"
else
  echo 'FACTORY_DOC_LANE=pixelrag' >>"$PRODUCT_ENV"
fi
grep -q '^SHINRAI_DOC_LANE=' "$PRODUCT_ENV" 2>/dev/null || echo 'SHINRAI_DOC_LANE=pixelrag' >>"$PRODUCT_ENV"

log "recreate factory with FACTORY_VISION_BACKEND=qwen9b…"
(cd "$REPO/deploy/product" && docker compose --env-file "$PRODUCT_ENV" up -d --force-recreate factory) >>"$LOG" 2>&1
sleep 3
docker inspect shinrai-factory --format '{{range .Config.Env}}{{println .}}{{end}}' | grep -E 'FACTORY_VISION|FACTORY_QWEN|FACTORY_WORKER' | tee -a "$LOG"

curl -fsS http://127.0.0.1:8009/v1/models >/dev/null || die "qwen9b :8009 down"
curl -fsS http://127.0.0.1:9011/health >/dev/null || die "unlimited-ocr :9011 down"
curl -fsS http://127.0.0.1:8420/health >/dev/null || die "factory :8420 down"

export FACTORY_QWEN9B_VL_URL="${FACTORY_QWEN9B_VL_URL:-http://127.0.0.1:8009/v1}"
export FACTORY_QWEN9B_DOC_URL="${FACTORY_QWEN9B_DOC_URL:-http://127.0.0.1:8009/v1}"
export FACTORY_GENIUS_URL="${FACTORY_GENIUS_URL:-http://127.0.0.1:8003/v1}"
export FACTORY_QA_URL="${FACTORY_QA_URL:-http://127.0.0.1:8003/v1}"
export FACTORY_INGEST_URL="${FACTORY_INGEST_URL:-http://127.0.0.1:8209}"
export SHINRAI_UNLIMITED_OCR_URL="${SHINRAI_UNLIMITED_OCR_URL:-http://127.0.0.1:9011}"
export FACTORY_VISION_BACKEND=qwen9b
export FACTORY_DOC_LANE=pixelrag
export FACTORY_UNLIMITED_OCR_URL="${SHINRAI_UNLIMITED_OCR_URL:-http://127.0.0.1:9011}"
export FACTORY_PIXELRAG_MAX_PAGES="${FACTORY_PIXELRAG_MAX_PAGES:-20}"

KERNEL_DIR="$REPO/projects/shinrai/factory/kernel"
VISION_DIR="$REPO/projects/shinrai/factory/vision"
FACTORY_DIR="$REPO/projects/shinrai/factory"
FACTORY_IMAGE="${FACTORY_EVAL_IMAGE:-shinrai-product-factory:latest}"

run_eval_py() {
  docker run --rm --network host \
    -v "${FACTORY_DIR}:/factory:ro" \
    -v "${DATASET}:/dataset:ro" \
    -v "${WORK_DIR}:/work" \
    -v "${SKETCH_DATASET}:/sketch:ro" \
    -e PYTHONPATH=/factory/kernel:/factory/vision \
    -e FACTORY_VISION_BACKEND=qwen9b \
    -e FACTORY_QWEN9B_VL_URL="$FACTORY_QWEN9B_VL_URL" \
    -e FACTORY_QWEN9B_DOC_URL="$FACTORY_QWEN9B_DOC_URL" \
    -e FACTORY_GENIUS_URL="$FACTORY_GENIUS_URL" \
    -e FACTORY_QA_URL="$FACTORY_QA_URL" \
    -e FACTORY_INGEST_URL="${FACTORY_INGEST_URL:-http://127.0.0.1:8209}" \
    -e FACTORY_DOC_LANE="${FACTORY_DOC_LANE:-pixelrag}" \
    -e FACTORY_UNLIMITED_OCR_URL="${FACTORY_UNLIMITED_OCR_URL:-http://127.0.0.1:9011}" \
    -e FACTORY_QWEN9B_DOC_URL="$FACTORY_QWEN9B_DOC_URL" \
    -e FACTORY_PIXELRAG_MAX_PAGES="${FACTORY_PIXELRAG_MAX_PAGES:-20}" \
    -e FACTORY_MAX_SKETCH_PAGES="${FACTORY_PIXELRAG_MAX_PAGES:-20}" \
    "$FACTORY_IMAGE" \
    python3 "$@"
}

LIMIT_ARGS=()
[[ "$LIMIT" != "0" ]] && LIMIT_ARGS=(--limit "$LIMIT")

# --- Handwritten sketch tier (14 PNGs) ---
log "=== handwritten-sketch tier (upload e2e) ==="
if [[ -f "$SKETCH_DATASET/manifest.json" ]]; then
  run_eval_py /factory/eval/run_sketch_eval.py \
    --dataset /sketch \
    --gate upload \
    --factory-url http://127.0.0.1:8420 \
    --tenant factory-eval \
    2>&1 | tee -a "$LOG" | tee "$WORK_DIR/handwritten-sketch.log" || true
else
  log "SKIP handwritten-sketch (no manifest at $SKETCH_DATASET)"
fi

# --- Client PDF tiers: easy, standard, complex ---
if [[ ! -f "$DATASET/manifest.json" ]]; then
  log "WARN: ai-test-data missing at $DATASET — only handwritten tier ran"
  log "report dir: $WORK_DIR"
  exit 0
fi

for TIER in easy standard complex; do
  log "=== PDF tier: $TIER ==="
  TIER_DIR="$WORK_DIR/$TIER"
  mkdir -p "$TIER_DIR"
  run_eval_py /factory/eval/run_ai_test_eval.py \
    --dataset /dataset \
    --tier "$TIER" \
    --vision-backend qwen9b \
    --gate api \
    --factory-url http://127.0.0.1:8420 \
    --ingest-url "${FACTORY_INGEST_URL:-http://127.0.0.1:8209}" \
    --work-dir "/work/$TIER" \
    "${LIMIT_ARGS[@]}" \
    2>&1 | tee -a "$LOG" | tee "$WORK_DIR/ai-test-${TIER}.log"
done

log "=== SUMMARY ==="
python3 - <<PY
import json
from pathlib import Path
work = Path("$WORK_DIR")
rows = []
for tier in ("handwritten", "easy", "standard", "complex"):
    if tier == "handwritten":
        logp = work / "handwritten-sketch.log"
        if logp.is_file():
            txt = logp.read_text()
            fail = txt.count("[FAIL]")
            pass_ = txt.count("[PASS]")
            rows.append((tier, pass_, pass_ + fail, 0, fail))
        continue
    p = work / tier / "ai_test_report.json"
    if not p.is_file():
        continue
    rep = json.loads(p.read_text())
    s = rep.get("summary", {}).get(tier, {})
    if not s:
        s = next(iter(rep.get("summary", {}).values()), {})
    rows.append((tier, s.get("ready", 0), s.get("total", 0), s.get("needs_clarify", 0), s.get("failed", 0)))
print(f"{'tier':12s} {'ready':>8s} {'clarify':>8s} {'failed':>8s}")
for tier, ready, total, clarify, failed in rows:
    if tier == "handwritten":
        print(f"{tier:12s} {ready:>3}/{total:<4} {'—':>8s} {failed:>8d}")
    else:
        print(f"{tier:12s} {ready:>3}/{total:<4} {clarify:>8d} {failed:>8d}")
print(f"full logs: $LOG")
print(f"artifacts: $WORK_DIR")
PY

log "DONE"
