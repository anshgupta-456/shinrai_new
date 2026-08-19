#!/usr/bin/env bash
# shinrai-h200-up.sh — STEP 1 command center: Spark / H200 AI plane.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Run ON the H200 (from shinrai checkout):
#   bash ops/shinrai-h200-up.sh              # bring up required plane
#   bash ops/shinrai-h200-up.sh --status     # health matrix only
#   bash ops/shinrai-h200-up.sh --force      # restart even if healthy
#   bash ops/shinrai-h200-up.sh --with-qwen  # also warm Factory Qwen :8009
#   bash ops/shinrai-h200-up.sh --with-12b   # also warm Gemma 12B vision :8005
#   bash ops/shinrai-h200-up.sh --skip-ocr
#
# REQUIRED (always):
#   :8900 Spark B1 (genius + embed + rerank) · :8910 genius OpenAI proxy
#   :9010 Unlimited-OCR · :8829 Paddle · :8209 ingest · :8211 ASR
#   :8700 SIL · :8210 GBrain · :8801 Hermes (when bringup includes them)
#
# COLD by default (laptop auto-warm / optional flags):
#   :8009 Qwen3.5-9B Factory VLM · :8005 Gemma 4 12B QAT vision
#
# STEP 2 (laptop): powershell -File ops/shinrai-laptop-up.ps1
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

FORCE=0
WITH_QWEN=0
WITH_12B=0
SKIP_OCR=0
MODE=up

for arg in "$@"; do
  case "$arg" in
    --status|-s) MODE=status ;;
    --force|-f) FORCE=1 ;;
    --with-qwen) WITH_QWEN=1 ;;
    --with-12b|--with-gemma12b) WITH_12B=1 ;;
    --skip-ocr) SKIP_OCR=1 ;;
    --up) MODE=up ;;
    -h|--help)
      sed -n '2,28p' "$0"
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

TOK="${SHINRAI_SPARK_TOKEN:?set SHINRAI_SPARK_TOKEN in the environment}"
if [[ -z "${SHINRAI_SPARK_TOKEN:-}" && -f "$HOME/.shinrai/spark-dev-tokens.txt" ]]; then
  TOK="$(awk -F: 'NF && $0 !~ /^#/ {print $1; exit}' "$HOME/.shinrai/spark-dev-tokens.txt" | tr -d '\r')"
fi
export SHINRAI_SPARK_TOKEN="$TOK"

_http_code() {
  local port="$1" path="$2"
  local -a hdr=()
  if [[ "$port" == "8900" || "$port" == "8910" ]]; then
    hdr=(-H "Authorization: Bearer ${SHINRAI_SPARK_TOKEN}")
  fi
  curl -sS -m 3 -o /dev/null -w '%{http_code}' "${hdr[@]}" "http://127.0.0.1:${port}${path}" 2>/dev/null || echo "000"
}

_listening() {
  ss -ltn 2>/dev/null | grep -qE ":${1}\\b"
}

_row() {
  # _row PORT PATH NAME ROLE
  # ROLE: REQUIRED | WARM | COLD-OK
  local port="$1" path="$2" name="$3" role="$4"
  local code state
  code="$(_http_code "$port" "$path")"
  if [[ "$code" =~ ^2 ]]; then
    state="UP"
  elif [[ "$code" == "401" || "$code" == "403" ]]; then
    state="UP(auth)"
  elif _listening "$port"; then
    state="LISTEN/$code"
  else
    state="DOWN"
  fi
  printf '  %-6s %-28s %-10s %-12s\n' "$port" "$name" "$role" "$state"
  if [[ "$role" == "REQUIRED" && "$state" == "DOWN" ]]; then
    return 1
  fi
  return 0
}

status_matrix() {
  local fail=0
  echo
  echo "======== STEP 1 — H200 / Spark command center ========"
  echo "host=$(hostname)  $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  printf '  %-6s %-28s %-10s %-12s\n' "PORT" "SERVICE" "NEED" "STATE"
  echo "  --------------------------------------------------------------"
  _row 8900 "/health/ready" "spark-gateway" "REQUIRED" || fail=1
  _row 8910 "/health" "genius-openai-proxy" "REQUIRED" || fail=1
  _row 8082 "/health" "spark-genius-engine" "REQUIRED" || fail=1
  _row 8080 "/health" "spark-embed-engine" "REQUIRED" || fail=1
  _row 8081 "/health" "spark-rerank-engine" "REQUIRED" || fail=1
  _row 9010 "/health" "unlimited-ocr" "REQUIRED" || fail=1
  _row 8829 "/health" "paddle-ocr-jpn" "REQUIRED" || fail=1
  _row 8209 "/health" "ingest-sidecar" "WARM" || true
  _row 8211 "/health" "asr-whisper" "WARM" || true
  _row 8700 "/health" "sil" "REQUIRED" || fail=1
  _row 8210 "/health" "gbrain" "REQUIRED" || fail=1
  _row 8801 "/health" "hermes-corp" "REQUIRED" || fail=1
  echo "  --- cold sidecars (OK down until Factory needs them) ---"
  _row 8009 "/v1/models" "qwen9b-factory-vlm" "COLD-OK" || true
  _row 8005 "/v1/models" "gemma12b-factory-vision" "COLD-OK" || true
  echo "  --------------------------------------------------------------"
  if command -v gpurun >/dev/null 2>&1; then
    echo
    gpurun --status 2>/dev/null | head -14 || true
  fi
  echo
  echo "Spark residency: max_llm_residents=1 · KV ~90GB (B1)"
  echo "STEP 2 (laptop): powershell -ExecutionPolicy Bypass -File ops/shinrai-laptop-up.ps1"
  if [[ "$fail" -ne 0 ]]; then
    echo
    log "STATUS: REQUIRED gaps — re-run: bash ops/shinrai-h200-up.sh"
    return 1
  fi
  log "STATUS: REQUIRED plane OK"
  return 0
}

status() {
  bash "$ROOT/ops/h200-server-port-audit.sh" || true
  status_matrix || true
}

warm_qwen() {
  if curl -fsS --max-time 3 "http://127.0.0.1:8009/v1/models" >/dev/null 2>&1; then
    log "Qwen :8009 already warm"
    return 0
  fi
  [[ -f "$ROOT/ops/h200-start-qwen9b-8009.sh" ]] || die "missing ops/h200-start-qwen9b-8009.sh"
  log "warming Qwen Factory VLM :8009 (needs a free GPU)"
  bash "$ROOT/ops/h200-start-qwen9b-8009.sh" || log "WARN: Qwen not up — Factory stays Pipeline A fail-soft"
}

warm_12b() {
  if curl -fsS --max-time 3 "http://127.0.0.1:8005/v1/models" >/dev/null 2>&1; then
    log "Gemma12B :8005 already warm"
    return 0
  fi
  [[ -f "$ROOT/ops/h200-start-gemma12b-8005.sh" ]] || die "missing ops/h200-start-gemma12b-8005.sh"
  if [[ ! -f "$HOME/ansh/models/gemma-4-12B-it/gemma-4-12B-it-qat-UD-Q4_K_XL.gguf" ]]; then
    log "QAT UD-Q4 missing — run: bash ops/h200-download-gemma12b-qat-q4.sh"
  fi
  log "warming Gemma 12B Factory vision :8005 (needs a free GPU)"
  bash "$ROOT/ops/h200-start-gemma12b-8005.sh" || log "WARN: Gemma12B not up — set FACTORY_VISION_BACKEND=gemma or use Pipeline A"
}

if [[ "$MODE" == "status" ]]; then
  status
  exit 0
fi

export FORCE_RESTART="$FORCE"
export SKIP_OCR
# Unlimited-OCR: 1 GPU (gpurun -g count), not 2
export GPU_ID="${GPU_ID:-1}"

log "STEP 1 — full H200 AI plane (Spark + OCR + ASR + ingest + paddle + agent/brain)"
log "  FORCE_RESTART=$FORCE  SKIP_OCR=$SKIP_OCR  OCR_GPU_COUNT=$GPU_ID  WITH_QWEN=$WITH_QWEN  WITH_12B=$WITH_12B"
bash "$ROOT/ops/h200-server-bringup.sh"

if [[ "$WITH_QWEN" == "1" ]]; then
  warm_qwen
fi
if [[ "$WITH_12B" == "1" ]]; then
  warm_12b
fi

# Always keep Spark plugin staged (weights symlinked) so cutover is one enable later.
if [[ -f "$ROOT/ops/h200-stage-gemma12b-for-spark.sh" ]]; then
  bash "$ROOT/ops/h200-stage-gemma12b-for-spark.sh" || log "WARN: gemma12b Spark stage skipped"
fi

status_matrix || true
log "H200 STEP 1 done — next: STEP 2 on laptop → ops/shinrai-laptop-up.ps1"
