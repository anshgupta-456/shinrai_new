#!/usr/bin/env bash
# Complex-tier eval — 10 AIテストデータ 複雑 PDFs via live Factory API.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Usage (WS):
#   bash ops/ws-factory-complex-eval.sh
#   bash ops/ws-factory-complex-eval.sh --limit 3
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
DATASET="${FACTORY_AI_TEST_DATASET:-/mnt/e/ai/datasets/factory/ai-test-data}"
WORK_DIR="${FACTORY_COMPLEX_EVAL_DIR:-/mnt/e/ai/datasets/factory/complex-eval-$(date +%Y%m%d-%H%M)}"
LIMIT="${FACTORY_EVAL_LIMIT:-10}"
LOG="${HOME}/.shinrai/complex-tier-eval.log"

log() { printf '[complex-eval] %s\n' "$*" | tee -a "$LOG"; }
die() { log "ERROR: $*"; exit 1; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --limit) LIMIT="$2"; shift 2 ;;
    --work-dir) WORK_DIR="$2"; shift 2 ;;
    --dataset) DATASET="$2"; shift 2 ;;
    *) die "unknown arg: $1" ;;
  esac
done

mkdir -p "$WORK_DIR" "$(dirname "$LOG")"
[[ -f "$DATASET/manifest.json" ]] || die "missing manifest at $DATASET"

log "deps check…"
curl -fsS http://127.0.0.1:8420/health >/dev/null || die "factory :8420 down"
curl -fsS http://127.0.0.1:8009/v1/models >/dev/null || die "qwen9b :8009 down"
curl -fsS http://127.0.0.1:9011/health >/dev/null || die "unlimited-ocr :9011 down"
curl -fsS http://127.0.0.1:8209/health >/dev/null || die "ingest :8209 down"

export FACTORY_DOC_LANE=pixelrag
export FACTORY_VISION_BACKEND=qwen9b
export FACTORY_PIPELINE_MODE=pipeline_a
export FACTORY_PIPELINE_TIMEOUT=1800
export FACTORY_PIXELRAG_COMPLEX_MAX_PAGES=12
export FACTORY_QA_REVERIFY=1
export FACTORY_DESIGNER=1
export FACTORY_TASK_PLANNER=1
export FACTORY_TASK_REVERIFY=1

FACTORY_DIR="$REPO/projects/shinrai/factory"
FACTORY_IMAGE="${FACTORY_EVAL_IMAGE:-shinrai-product-factory:latest}"

log "=== complex tier limit=$LIMIT work_dir=$WORK_DIR ==="
docker run --rm --network host \
  -v "${FACTORY_DIR}:/factory:ro" \
  -v "${DATASET}:/dataset:ro" \
  -v "${WORK_DIR}:/work" \
  -e PYTHONPATH=/factory/kernel:/factory/vision \
  -e FACTORY_DOC_LANE=pixelrag \
  -e FACTORY_VISION_BACKEND=qwen9b \
  -e FACTORY_PIPELINE_MODE=pipeline_a \
  -e FACTORY_QWEN9B_VL_URL="${FACTORY_QWEN9B_VL_URL:-http://127.0.0.1:8009/v1}" \
  -e FACTORY_QWEN9B_DOC_URL="${FACTORY_QWEN9B_DOC_URL:-http://127.0.0.1:8009/v1}" \
  -e FACTORY_UNLIMITED_OCR_URL="${SHINRAI_UNLIMITED_OCR_URL:-http://127.0.0.1:9011}" \
  -e FACTORY_INGEST_URL="${FACTORY_INGEST_URL:-http://127.0.0.1:8209}" \
  -e FACTORY_PIXELRAG_MAX_PAGES="${FACTORY_PIXELRAG_MAX_PAGES:-20}" \
  "$FACTORY_IMAGE" \
  python3 /factory/eval/run_ai_test_eval.py \
    --dataset /dataset \
    --tier complex \
    --gate api \
    --doc-lane pixelrag \
    --vision-backend qwen9b \
    --factory-url http://127.0.0.1:8420 \
    --work-dir /work \
    --api-timeout 1800 \
    --limit "$LIMIT" \
  2>&1 | tee -a "$LOG" | tee "$WORK_DIR/run.log"

log "=== SUMMARY ==="
python3 - <<PY
import json
from pathlib import Path
p = Path("$WORK_DIR") / "ai_test_report.json"
if not p.is_file():
    print("no report yet")
    raise SystemExit(1)
rep = json.loads(p.read_text())
s = rep.get("summary", {}).get("complex", next(iter(rep.get("summary", {}).values()), {}))
print(f"complex: {s.get('ready',0)}/{s.get('total',0)} ready  clarify={s.get('needs_clarify',0)} fail={s.get('failed',0)} rate={s.get('ready_rate',0):.1%}")
print(f"report: $WORK_DIR/ai_test_report.json")
for r in rep.get("results", []):
    fugu = r.get("pipeline") or {}
    print(f"  {r.get('status','?'):14} {r.get('elapsed_s',0):6.0f}s  lane={r.get('doc_lane') or '-'}  mode={fugu.get('pipeline_mode','?')}  {r.get('filename','')[:50]}")
PY
