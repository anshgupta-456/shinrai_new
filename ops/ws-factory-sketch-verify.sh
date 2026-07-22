#!/usr/bin/env bash
# ws-factory-sketch-verify.sh — run FACTORY sketch dataset gates on WS
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
DEST="${FACTORY_DATASET_DEST:-/mnt/e/ai/datasets/factory}"
SKETCH_DIR="$DEST/handwritten-sketch"
TROCR_DIR="$DEST/trocr-engineering"
KERNEL="$REPO/projects/shinrai/factory/kernel"
EVAL="$REPO/projects/shinrai/factory/eval"

export FACTORY_INGEST_URL="${FACTORY_INGEST_URL:-http://127.0.0.1:8209}"
export FACTORY_URL="${FACTORY_URL:-http://127.0.0.1:8420}"
export FACTORY_GENIUS_URL="${FACTORY_GENIUS_URL:-http://127.0.0.1:8005/v1}"
export FACTORY_VISION_MODEL="${FACTORY_VISION_MODEL:-factory-vision}"
export FACTORY_DATASET_ROOT="$SKETCH_DIR"
export FACTORY_TROCR_VAL_DIR="$TROCR_DIR"
export FACTORY_TROCR_MIN_PASS="${FACTORY_TROCR_MIN_PASS:-0.10}"
export FACTORY_TROCR_LIMIT="${FACTORY_TROCR_LIMIT:-50}"
export FACTORY_EVAL_GATE="${FACTORY_EVAL_GATE:-ir,ocr,api}"
export FACTORY_OCR_URL="${FACTORY_OCR_URL:-http://127.0.0.1:8829}"
AI_TEST_DIR="$DEST/ai-test-data"
export FACTORY_AI_TEST_LIMIT="${FACTORY_AI_TEST_LIMIT:-0}"
export FACTORY_AI_TEST_TIER="${FACTORY_AI_TEST_TIER:-}"

log() { printf '[ws-factory-sketch-verify] %s\n' "$*"; }
die() { printf '[ws-factory-sketch-verify] ERROR: %s\n' "$*" >&2; exit 1; }

[[ -f "$SKETCH_DIR/manifest.json" ]] || die "missing corpus — run ops/ws-factory-datasets-fetch.sh first"

log "kernel unit + IR eval"
cd "$KERNEL"
uv sync -q
uv run pytest -q
uv run python ../eval/run_eval.py

log "sketch corpus gates (ingest + api + optional hybrid)"
cd "$KERNEL"
uv sync -q
uv run python ../eval/run_sketch_eval.py \
  --dataset "$SKETCH_DIR" \
  --gate "$FACTORY_EVAL_GATE" \
  ${FACTORY_TROCR_VAL_DIR:+--trocr-val "$TROCR_DIR"} \
  --trocr-limit "$FACTORY_TROCR_LIMIT"

if [[ -f "$AI_TEST_DIR/manifest.json" && "${FACTORY_SKIP_AI_TEST:-0}" != "1" ]]; then
  log "ai-test-data tier eval (customer PDFs)"
  extra=()
  [[ -n "$FACTORY_AI_TEST_TIER" ]] && extra+=(--tier "$FACTORY_AI_TEST_TIER")
  [[ "$FACTORY_AI_TEST_LIMIT" != "0" ]] && extra+=(--limit "$FACTORY_AI_TEST_LIMIT")
  uv run python ../eval/run_ai_test_eval.py \
    --dataset "$AI_TEST_DIR" \
    --gate hybrid \
    "${extra[@]}"
fi

log "all FACTORY sketch verification gates passed"
