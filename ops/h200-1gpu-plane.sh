#!/usr/bin/env bash
# H200 1-GPU AI plane helper.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Law: ONE gpurun GPU for us. Spark B1 = genius+embed+rerank. No Qwen/Qwopus sidecar.
# OCR: co-resident only via ops/h200-1gpu-plane.sh --with-ocr (restarts Spark under one job).
#
# Usage ON H200:
#   bash ops/h200-1gpu-plane.sh --status
#   bash ops/h200-1gpu-plane.sh --stop-extras          # kill :8009 Qwen
#   bash ops/h200-spark-b1-bringup.sh                  # Spark on 1 GPU (preferred restore)
#   bash ops/h200-1gpu-plane.sh --with-ocr             # Spark+OCR same GPU (brief downtime)
set -euo pipefail

ROOT="${SHINRAI_WS_ROOT:-$HOME/ansh/shinrai/shinrai_new}"
GATEWAY="${SHINRAI_SPARK_BASE_URL:-http://127.0.0.1:8900}"
OCR_PORT="${SHINRAI_UNLIMITED_OCR_PORT:-9010}"
CUTOVER_TOKEN="${SHINRAI_SPARK_TOKEN:-shinrai-h200-cutover-lab}"
UOCR_SRC="${PLANE_UOCR_SRC:-$ROOT/projects/shinrai/ingest/unlimited-ocr}"
UOCR_MODEL_DIR="${PLANE_UOCR_MODEL_DIR:-$HOME/ansh/models/unlimited-ocr}"
LOG_DIR="${H200_1GPU_LOG_DIR:-$HOME/logs}"
OCR_LOG="$LOG_DIR/unlimited-ocr-1gpu.log"
mkdir -p "$LOG_DIR"

MODE=status
WITH_OCR=0
for arg in "$@"; do
  case "$arg" in
    --status) MODE=status ;;
    --stop-extras) MODE=stop-extras ;;
    --with-ocr) MODE=with-ocr; WITH_OCR=1 ;;
    -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
  esac
done

log() { printf '[h200-1gpu] %s\n' "$*"; }
die() { echo "ERROR: $*" >&2; exit 1; }

spark_live() {
  curl -fsS --max-time 3 -H "Authorization: Bearer ${CUTOVER_TOKEN}" "$GATEWAY/health/live" >/dev/null 2>&1
}
ocr_ok() { curl -fsS --max-time 3 "http://127.0.0.1:${OCR_PORT}/health" >/dev/null 2>&1; }
qwen_up() { curl -fsS --max-time 2 http://127.0.0.1:8009/v1/models >/dev/null 2>&1; }

stop_extras() {
  log "stopping Qwen :8009 (second-GPU sidecar forbidden on 1-GPU plane)"
  fuser -k 8009/tcp 2>/dev/null || true
  pkill -f 'Qwen3.5-9B|--port 8009|qwen35-9b-vision' 2>/dev/null || true
  sleep 1
  qwen_up && log "WARN Qwen still up" || log "Qwen DOWN (expected)"
}

status() {
  gpurun --status || true
  spark_live && log "Spark :8900 LIVE (1-GPU plane)" || log "Spark :8900 DOWN"
  ocr_ok && log "OCR :${OCR_PORT} UP" || log "OCR :${OCR_PORT} DOWN (fail-soft OK)"
  qwen_up && log "Qwen :8009 UP — VIOLATION (kill with --stop-extras)" || log "Qwen :8009 DOWN (expected)"
  ss -ltn | grep -E '8900|8910|9010|8009|8080|8081|8082' || true
}

# Start OCR inside the CURRENT gpurun allocation by attaching as a sibling is
# impossible across jobs. --with-ocr restarts Spark B1 then launches OCR in a
# follow-up gpurun -g 1 ONLY if a free GPU exists — that would be 2 GPUs.
# True co-resident OCR requires a single supervisor (see spark bringup + manual
# OCR start while CUDA_VISIBLE_DEVICES is inherited). Practical path today:
# keep OCR fail-soft OR run OCR on the same card by starting it from inside
# the Spark gpurun process tree (nsenter) — not automated here.
#
# Safe default: restore Spark 1-GPU via B1; leave OCR down unless operator
# starts Unlimited-OCR under the SAME gpurun job manually.

with_ocr_note() {
  stop_extras
  spark_live || die "Spark down — run: bash $ROOT/ops/h200-spark-b1-bringup.sh"
  if ocr_ok; then
    log "OCR already up"
    status
    exit 0
  fi
  [[ -x "$UOCR_SRC/.venv/bin/python" ]] || die "OCR venv missing: $UOCR_SRC/.venv"
  [[ -d "$UOCR_MODEL_DIR" ]] || die "OCR weights missing: $UOCR_MODEL_DIR"

  # If we take a second gpurun GPU we violate 1-GPU law. Refuse.
  local ours idle
  ours="$(gpurun --status 2>/dev/null | grep -c "anshgupta456ansh" || true)"
  idle="$(gpurun --status 2>/dev/null | grep -c "idle" || true)"
  log "our GPU jobs≈$ours idle≈$idle"
  log "REFUSING second gpurun allocation for OCR (would break 1-GPU law)."
  log "Options: (1) keep OCR fail-soft  (2) rebuild Spark under a co-resident supervisor later"
  log "Pipeline A + ingest Paddle still work without Unlimited-OCR."
  status
  exit 0
}

case "$MODE" in
  status) status ;;
  stop-extras) stop_extras; status ;;
  with-ocr) with_ocr_note ;;
esac
