#!/usr/bin/env bash
# shinrai-h200-up.sh — STEP 1: H200 AI plane on ONE GPU.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Run ON the H200 (from shinrai checkout):
#   bash ops/shinrai-h200-up.sh              # Spark+OCR on 1 GPU + CPU sidecars + Hermes/GBrain
#   bash ops/shinrai-h200-up.sh --status
#   bash ops/shinrai-h200-up.sh --force      # restart even if healthy
#
# ONE GPU. Qwen :8009 and Gemma12B :8005 stay off. Factory VLM = Pipeline A + genius :8910.
# Extra-GPU sidecars require an explicit override:
#   bash ops/shinrai-h200-up.sh --allow-extra-gpu --with-qwen
#
# REQUIRED:
#   :8900 Spark (genius + embed + rerank) · :8910 genius OpenAI proxy
#   :9010 Unlimited-OCR (same gpurun as Spark) · :8829 Paddle · :8209 ingest · :8211 ASR
#   :8210 GBrain · Hermes SKU mutex (:8899 warm; only the active SKU hot on 8801/8802/8805)
#
# STEP 2 (laptop): powershell -File ops/shinrai-tunnel-up.ps1
# STEP 3 (laptop): powershell -File ops/shinrai-laptop-up.ps1
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

FORCE=0
WITH_QWEN=0
WITH_12B=0
SKIP_OCR=0
ALLOW_EXTRA_GPU=0
MODE=up

for arg in "$@"; do
  case "$arg" in
    --status|-s) MODE=status ;;
    --force|-f) FORCE=1 ;;
    --with-qwen) WITH_QWEN=1 ;;
    --with-12b|--with-gemma12b) WITH_12B=1 ;;
    --allow-extra-gpu) ALLOW_EXTRA_GPU=1 ;;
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

TOK="${SHINRAI_SPARK_TOKEN:-}"
if [[ -z "$TOK" && -f "$HOME/.shinrai/spark-dev-tokens.txt" ]]; then
  TOK="$(awk -F: 'NF && $0 !~ /^#/ {print $1; exit}' "$HOME/.shinrai/spark-dev-tokens.txt" | tr -d '\r')"
fi
[[ -n "$TOK" ]] || die "set SHINRAI_SPARK_TOKEN or ~/.shinrai/spark-dev-tokens.txt"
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
  _row 8700 "/health" "sil" "WARM" || true
  _row 8230 "/healthz" "searxng-web" "WARM" || true
  _row 8210 "/health" "gbrain" "REQUIRED" || fail=1
  _row 8899 "/health" "hermes-sku-warm" "REQUIRED" || fail=1
  _row 8801 "/health" "hermes-corp" "COLD-OK" || true
  _row 8802 "/health" "hermes-edu" "COLD-OK" || true
  _row 8805 "/health" "hermes-factory" "COLD-OK" || true
  if ! curl -sf --max-time 3 http://127.0.0.1:8801/health >/dev/null 2>&1 \
    && ! curl -sf --max-time 3 http://127.0.0.1:8802/health >/dev/null 2>&1 \
    && ! curl -sf --max-time 3 http://127.0.0.1:8805/health >/dev/null 2>&1; then
    log "STATUS: no Hermes SKU is hot (need one of :8801/:8802/:8805)"
    fail=1
  fi
  echo "  --- extra GPU sidecars (must stay DOWN on 1-GPU plane) ---"
  _row 8009 "/v1/models" "qwen9b-factory-vlm" "MUST-DOWN" || true
  _row 8005 "/v1/models" "gemma12b-factory-vision" "MUST-DOWN" || true
  echo "  --------------------------------------------------------------"
  if curl -fsS --max-time 2 http://127.0.0.1:8009/v1/models >/dev/null 2>&1 \
    || curl -fsS --max-time 2 http://127.0.0.1:8005/v1/models >/dev/null 2>&1; then
    log "STATUS: extra GPU sidecar is UP — 1-GPU plane violated"
    fail=1
  fi
  if command -v gpurun >/dev/null 2>&1; then
    echo
    gpurun --status 2>/dev/null | head -14 || true
  fi
  echo
  echo "Spark residency: max_llm_residents=1 · Spark+OCR share ONE gpurun"
  echo "Hermes SKU mutex: one gateway hot; siblings cold until Core warms :8899"
  echo "STEP 2 (laptop): powershell -ExecutionPolicy Bypass -File ops/shinrai-tunnel-up.ps1"
  echo "STEP 3 (laptop): powershell -ExecutionPolicy Bypass -File ops/shinrai-laptop-up.ps1"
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
  if [[ "$ALLOW_EXTRA_GPU" != "1" ]]; then
    die "Qwen :8009 needs a second GPU. Refusing. Pass --allow-extra-gpu --with-qwen only if you mean it."
  fi
  if curl -fsS --max-time 3 "http://127.0.0.1:8009/v1/models" >/dev/null 2>&1; then
    log "Qwen :8009 already warm"
    return 0
  fi
  [[ -f "$ROOT/ops/h200-start-qwen9b-8009.sh" ]] || die "missing ops/h200-start-qwen9b-8009.sh"
  log "warming Qwen Factory VLM :8009 (needs a free GPU)"
  bash "$ROOT/ops/h200-start-qwen9b-8009.sh" || log "WARN: Qwen not up — Factory stays Pipeline A fail-soft"
}

warm_12b() {
  if [[ "$ALLOW_EXTRA_GPU" != "1" ]]; then
    die "Gemma12B :8005 needs a second GPU. Refusing. Pass --allow-extra-gpu --with-12b only if you mean it."
  fi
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
export GPU_ID="${GPU_ID:-1}"

if [[ "$WITH_QWEN" == "1" || "$WITH_12B" == "1" ]] && [[ "$ALLOW_EXTRA_GPU" != "1" ]]; then
  die "--with-qwen / --with-12b start a second GPU. Default is 1 GPU. Pass --allow-extra-gpu if you really want that."
fi

log "STEP 1 — 1-GPU AI plane (Spark + OCR together) then CPU sidecars + Hermes/GBrain"
log "  FORCE_RESTART=$FORCE  SKIP_OCR=$SKIP_OCR  ALLOW_EXTRA_GPU=$ALLOW_EXTRA_GPU"

if [[ "$SKIP_OCR" == "1" ]]; then
  log "SKIP_OCR=1 — Spark B1 only (still one gpurun), no Unlimited-OCR"
  export SKIP_OCR=1
  bash "$ROOT/ops/h200-server-bringup.sh"
else
  bash "$ROOT/ops/h200-1gpu-plane.sh"
  export SKIP_SPARK=1
  export SKIP_OCR=1
  log "CPU remainder: paddle · ingest · ASR · SearXNG · genius proxy · Hermes ×3 · GBrain"
  bash "$ROOT/ops/h200-server-bringup.sh"
fi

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
log "H200 STEP 1 done — next: laptop tunnel then laptop-up"
