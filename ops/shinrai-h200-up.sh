#!/usr/bin/env bash
# shinrai-h200-up.sh — ONE command: full H200 AI plane (Spark + models + OCR + …).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Run ON the H200 (from shinrai checkout):
#   bash ops/shinrai-h200-up.sh
#   bash ops/shinrai-h200-up.sh --status
#   bash ops/shinrai-h200-up.sh --force          # restart even if healthy
#   bash ops/shinrai-h200-up.sh --with-qwen      # also warm Factory VLM :8009
#   bash ops/shinrai-h200-up.sh --skip-ocr
#
# Brings up:
#   Spark B1 :8900   — genius + embed + rerank (scheduler + 90GB KV via B1 bringup)
#   Genius proxy :8910
#   Unlimited-OCR :9010 (1 GPU by default)
#   Paddle :8829 · Ingest :8209 · ASR :8211
# Optional:
#   Qwen3.5-9B :8009 (Factory VLM — warm on demand)
#
# Does NOT start laptop Core/FE/Hermes/Factory — use ops/shinrai-laptop-up.ps1 there.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

FORCE=0
WITH_QWEN=0
SKIP_OCR=0
MODE=up

for arg in "$@"; do
  case "$arg" in
    --status|-s) MODE=status ;;
    --force|-f) FORCE=1 ;;
    --with-qwen) WITH_QWEN=1 ;;
    --skip-ocr) SKIP_OCR=1 ;;
    --up) MODE=up ;;
    -h|--help)
      sed -n '2,22p' "$0"
      exit 0
      ;;
    *)
      echo "ERROR: unknown arg: $arg" >&2
      exit 1
      ;;
  esac
done

die() { echo "ERROR: $*" >&2; exit 1; }
log() { printf '[h200-up] %s\n' "$*"; }

[[ -f "$ROOT/ops/h200-server-bringup.sh" ]] || die "missing ops/h200-server-bringup.sh"
[[ -f "$ROOT/ops/h200-server-port-audit.sh" ]] || die "missing ops/h200-server-port-audit.sh"

TOK="${SHINRAI_SPARK_TOKEN:-shinrai-h200-cutover-lab}"
if [[ -z "${SHINRAI_SPARK_TOKEN:-}" && -f "$HOME/.shinrai/spark-dev-tokens.txt" ]]; then
  TOK="$(awk -F: 'NF && $0 !~ /^#/ {print $1; exit}' "$HOME/.shinrai/spark-dev-tokens.txt" | tr -d '\r')"
fi
export SHINRAI_SPARK_TOKEN="$TOK"

status() {
  log "port audit"
  bash "$ROOT/ops/h200-server-port-audit.sh" || true
  if command -v gpurun >/dev/null 2>&1; then
    echo
    gpurun --status || true
  fi
  echo
  echo "Spark KV / residency (from B1 bringup when live):"
  echo "  SPARK_MEMORY__KV_POOL_BYTES=90000000000"
  echo "  SPARK_ENGINE_KV_POOL_BYTES=90000000000"
  echo "  SPARK_MODELS__MAX_LLM_RESIDENTS=1"
  echo
  echo "Laptop next:"
  echo "  powershell -ExecutionPolicy Bypass -File ops/shinrai-laptop-up.ps1"
}

if [[ "$MODE" == "status" ]]; then
  status
  exit 0
fi

export FORCE_RESTART="$FORCE"
export SKIP_OCR
# Unlimited-OCR: 1 GPU (gpurun -g count), not 2
export GPU_ID="${GPU_ID:-1}"

log "FULL H200 AI plane bring-up (Spark scheduler+KV + OCR + ASR + ingest + paddle)"
log "  FORCE_RESTART=$FORCE  SKIP_OCR=$SKIP_OCR  OCR_GPU_COUNT=$GPU_ID  WITH_QWEN=$WITH_QWEN"
bash "$ROOT/ops/h200-server-bringup.sh"

if [[ "$WITH_QWEN" == "1" ]]; then
  if curl -fsS --max-time 3 "http://127.0.0.1:8009/v1/models" >/dev/null 2>&1; then
    log "Qwen :8009 already warm"
  else
    [[ -f "$ROOT/ops/h200-start-qwen9b-8009.sh" ]] || die "missing ops/h200-start-qwen9b-8009.sh"
    log "warming Qwen Factory VLM :8009 (needs a free GPU)"
    bash "$ROOT/ops/h200-start-qwen9b-8009.sh" || log "WARN: Qwen not up — Factory stays Pipeline A fail-soft"
  fi
fi

status
log "H200 UP OK — on laptop run: ops/shinrai-laptop-up.ps1"
