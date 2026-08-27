#!/usr/bin/env bash
# laptop-qwen9b-sidecar.sh — optional Qwen3.5-9B sidecar lifecycle (Era B / M3).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# NOT Spark-resident. Separate process + lifecycle from genius/embed/rerank.
# Architecture: docs/implementation/product-ws-to-spark-local-matrix.md
#   Qwen9B → H200 sidecar when warm; else Factory fail-soft (Pipeline A / UOCR).
#
# Usage (repo root, Git Bash):
#   bash ops/laptop-qwen9b-sidecar.sh --status
#   bash ops/laptop-qwen9b-sidecar.sh --health
#   bash ops/laptop-qwen9b-sidecar.sh --enable-env     # cutover env + flag (URLs → :8009)
#   bash ops/laptop-qwen9b-sidecar.sh --disable-env    # M1 posture (empty URLs)
#   bash ops/laptop-qwen9b-sidecar.sh --wire-factory   # recreate Factory CAD with Qwen on
#   bash ops/laptop-qwen9b-sidecar.sh --unwire-factory # recreate Factory CAD Qwen off
#   bash ops/laptop-qwen9b-sidecar.sh --up-local       # WS/local docker (needs GPU+GGUF)
#   bash ops/laptop-qwen9b-sidecar.sh --down-local
#   bash ops/laptop-qwen9b-sidecar.sh --tunnel-hint    # H200 loopback tunnel recipe
#   bash ops/laptop-qwen9b-sidecar.sh --prove          # requires :8009 warm
#   bash ops/laptop-qwen9b-sidecar.sh --prove-failsoft # Factory healthy with Qwen off
#
# Opt-in flag: SHINRAI_CUTOVER_ENABLE_QWEN=1
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PORT="${QWEN9B_PORT:-8009}"
URL_HOST="${QWEN9B_URL_HOST:-http://127.0.0.1:${PORT}/v1}"
URL_DOCKER="${QWEN9B_URL_DOCKER:-http://host.docker.internal:${PORT}/v1}"
ENV_FILE="${SHINRAI_SPARK_CUTOVER_ENV_FILE:-}"
if [[ -z "$ENV_FILE" ]]; then
  if [[ -n "${USERPROFILE:-}" && -d "$USERPROFILE/.shinrai" ]]; then
    ENV_FILE="$USERPROFILE/.shinrai/spark-cutover.env"
  else
    ENV_FILE="${HOME}/.shinrai/spark-cutover.env"
  fi
fi
MODE=status

for arg in "$@"; do
  case "$arg" in
    --status) MODE=status ;;
    --health) MODE=health ;;
    --enable-env) MODE=enable-env ;;
    --disable-env) MODE=disable-env ;;
    --wire-factory) MODE=wire-factory ;;
    --unwire-factory) MODE=unwire-factory ;;
    --up-local) MODE=up-local ;;
    --down-local) MODE=down-local ;;
    --tunnel-hint) MODE=tunnel-hint ;;
    --prove) MODE=prove ;;
    --prove-failsoft) MODE=prove-failsoft ;;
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
log() { printf '[qwen9b-sidecar] %s\n' "$*"; }

qwen_healthy() {
  curl -fsS --max-time 3 "http://127.0.0.1:${PORT}/v1/models" >/dev/null 2>&1
}

factory_healthy() {
  curl -fsS --max-time 3 "http://127.0.0.1:8420/health" >/dev/null 2>&1
}

upsert_env() {
  local key="$1" val="$2"
  mkdir -p "$(dirname "$ENV_FILE")"
  touch "$ENV_FILE"
  if grep -q "^${key}=" "$ENV_FILE" 2>/dev/null; then
    # portable in-place without depending on GNU sed -i
    local tmp
    tmp="$(mktemp)"
    awk -v k="$key" -v v="$val" 'BEGIN{FS=OFS="="} $1==k {$0=k"="v} {print}' "$ENV_FILE" >"$tmp"
    mv "$tmp" "$ENV_FILE"
  else
    echo "${key}=${val}" >>"$ENV_FILE"
  fi
}

remove_env_keys() {
  local tmp
  tmp="$(mktemp)"
  grep -Ev '^(SHINRAI_CUTOVER_ENABLE_QWEN|SHINRAI_QWEN9B_DOC_URL|SHINRAI_QWEN9B_DOC_MODEL|FACTORY_QWEN9B_VL_URL|FACTORY_QWEN9B_DOC_URL|FACTORY_QWEN9B_VL_MODEL|FACTORY_QWEN9B_DOC_MODEL|FACTORY_VISION_BACKEND|FACTORY_WORKER_DEFAULT)=' \
    "$ENV_FILE" >"$tmp" 2>/dev/null || true
  mv "$tmp" "$ENV_FILE"
}

enable_env() {
  log "writing optional-on keys → $ENV_FILE"
  upsert_env SHINRAI_CUTOVER_ENABLE_QWEN 1
  upsert_env SHINRAI_QWEN9B_DOC_URL "$URL_HOST"
  upsert_env SHINRAI_QWEN9B_DOC_MODEL qwen35-9b-vision
  upsert_env FACTORY_QWEN9B_VL_URL "$URL_HOST"
  upsert_env FACTORY_QWEN9B_DOC_URL "$URL_HOST"
  upsert_env FACTORY_QWEN9B_VL_MODEL qwen35-9b-vision
  upsert_env FACTORY_QWEN9B_DOC_MODEL qwen35-9b-vision
  upsert_env FACTORY_VISION_BACKEND qwen9b
  upsert_env FACTORY_WORKER_DEFAULT qwen9b
  log "enabled. Warm sidecar then: bash ops/laptop-qwen9b-sidecar.sh --wire-factory"
  log "H200 path: warm Qwen on host :8009, then bash ops/vision-tunnel.sh user@h200"
}

disable_env() {
  log "Core PixelRAG Qwen doc off; Factory genius stays Spark Qwen :8083 → $ENV_FILE"
  if [[ -f "$ENV_FILE" ]]; then
    remove_env_keys
  fi
  mkdir -p "$(dirname "$ENV_FILE")"
  touch "$ENV_FILE"
  upsert_env SHINRAI_CUTOVER_ENABLE_QWEN 0
  upsert_env SHINRAI_QWEN9B_DOC_URL ""
  upsert_env FACTORY_QWEN9B_DOC_URL ""
  upsert_env FACTORY_QWEN9B_VL_URL "http://127.0.0.1:8083/v1"
  upsert_env FACTORY_VISION_BACKEND qwen9b
  upsert_env FACTORY_WORKER_DEFAULT qwen9b
  upsert_env FACTORY_GENIUS_URL "http://127.0.0.1:8083/v1"
  log "disabled :8009 sidecar. Factory remains Qwen factory-vlm :8083"
}

wire_factory() {
  export SHINRAI_CUTOVER_ENABLE_QWEN=1
  export SHINRAI_QWEN9B_DOC_URL="${SHINRAI_QWEN9B_DOC_URL:-$URL_HOST}"
  export FACTORY_QWEN9B_VL_URL="${FACTORY_QWEN9B_VL_URL:-$URL_HOST}"
  export FACTORY_QWEN9B_DOC_URL="${FACTORY_QWEN9B_DOC_URL:-$URL_HOST}"
  export FACTORY_VISION_BACKEND=qwen9b
  export FACTORY_WORKER_DEFAULT=qwen9b
  # Docker needs host gateway for laptop-tunneled :8009
  export FACTORY_QWEN9B_VL_URL="${FACTORY_QWEN9B_VL_URL/127.0.0.1/host.docker.internal}"
  export FACTORY_QWEN9B_VL_URL="${FACTORY_QWEN9B_VL_URL/localhost/host.docker.internal}"
  export FACTORY_QWEN9B_DOC_URL="${FACTORY_QWEN9B_DOC_URL/127.0.0.1/host.docker.internal}"
  export FACTORY_QWEN9B_DOC_URL="${FACTORY_QWEN9B_DOC_URL/localhost/host.docker.internal}"
  export SHINRAI_QWEN9B_DOC_URL="${SHINRAI_QWEN9B_DOC_URL/127.0.0.1/host.docker.internal}"
  log "wiring Factory CAD with Qwen URLs (VL=${FACTORY_QWEN9B_VL_URL})"
  bash "$ROOT/ops/laptop-factory-cutover-up.sh" --up
  if qwen_healthy; then
    log "OK :${PORT} warm — Factory may use VLM fallback"
  else
    log "WARN :${PORT} down — Factory fail-soft (Pipeline A / UOCR); warm sidecar or tunnel"
  fi
  echo "LAPTOP_QWEN9B_WIRE_FACTORY_OK"
}

unwire_factory() {
  export SHINRAI_CUTOVER_ENABLE_QWEN=0
  export FACTORY_QWEN9B_DOC_URL=""
  export SHINRAI_QWEN9B_DOC_URL=""
  export FACTORY_QWEN9B_VL_URL="${FACTORY_QWEN9B_VL_URL:-http://host.docker.internal:8083/v1}"
  export FACTORY_VISION_BACKEND=qwen9b
  export FACTORY_WORKER_DEFAULT=qwen9b
  log "unwiring :8009 sidecar — Factory genius stays Qwen :8083"
  bash "$ROOT/ops/laptop-factory-cutover-up.sh" --up
  echo "LAPTOP_QWEN9B_UNWIRE_FACTORY_OK"
}

prove() {
  qwen_healthy || die "QWEN9B_PROVE_FAIL — :${PORT}/v1/models not reachable (tunnel or --up-local first)"
  log "OK qwen :${PORT}/v1/models"
  local models
  models="$(curl -fsS --max-time 5 "http://127.0.0.1:${PORT}/v1/models" || true)"
  echo "$models" | head -c 400
  echo
  echo "LAPTOP_QWEN9B_PROVE_OK"
}

prove_failsoft() {
  factory_healthy || die "Factory :8420 down — start M2 first (bash ops/laptop-factory-cutover-up.sh --up)"
  log "OK factory :8420/health (required for fail-soft)"
  # With Qwen down, Factory must still answer /samples (Pipeline A path intact)
  curl -fsS --max-time 8 "http://127.0.0.1:8420/samples" | grep -q 'sample_count' \
    || die "Factory /samples failed while proving fail-soft"
  log "OK factory /samples"
  if qwen_healthy; then
    log "NOTE :${PORT} is warm — fail-soft path still valid when URLs empty / backend=gemma"
  else
    log "OK :${PORT} down — optional sidecar absent (expected for fail-soft)"
  fi
  # Env posture: unless ENABLE_QWEN=1, VL URL should be empty inside factory container
  if [[ "${SHINRAI_CUTOVER_ENABLE_QWEN:-0}" != "1" ]]; then
    local vl
    vl="$(docker exec shinrai-factory printenv FACTORY_QWEN9B_VL_URL 2>/dev/null || echo "")"
    if [[ -n "$vl" ]]; then
      log "WARN Factory container still has FACTORY_QWEN9B_VL_URL=$vl — run --unwire-factory"
    else
      log "OK Factory FACTORY_QWEN9B_VL_URL empty (no llm-qwen9b DNS)"
    fi
  fi
  echo "LAPTOP_QWEN9B_FAILSOFT_OK"
}

case "$MODE" in
  status)
    if qwen_healthy; then
      log "qwen :${PORT} UP"
    else
      log "qwen :${PORT} DOWN (optional — fail-soft)"
    fi
    if factory_healthy; then
      log "factory :8420 UP"
    else
      log "factory :8420 DOWN"
    fi
    log "ENABLE_QWEN=${SHINRAI_CUTOVER_ENABLE_QWEN:-0} env_file=$ENV_FILE"
    ;;
  health)
    if qwen_healthy; then
      echo "QWEN9B_HEALTH_OK"
      exit 0
    fi
    echo "QWEN9B_HEALTH_DOWN"
    exit 1
    ;;
  enable-env) enable_env ;;
  disable-env) disable_env ;;
  wire-factory) wire_factory ;;
  unwire-factory) unwire_factory ;;
  up-local)
    [[ -f "$ROOT/ops/ws-qwen9b-vision.sh" ]] || die "missing ops/ws-qwen9b-vision.sh"
    log "delegating to ops/ws-qwen9b-vision.sh (needs GPU image + staged GGUF + llm-stack-net)"
    bash "$ROOT/ops/ws-qwen9b-vision.sh"
    prove
    ;;
  down-local)
    docker rm -f "${QWEN9B_CONTAINER:-llm-qwen9b}" >/dev/null 2>&1 || true
    log "local container removed (if any)"
    echo "LAPTOP_QWEN9B_DOWN_LOCAL_OK"
    ;;
  tunnel-hint)
    cat <<EOF
# H200 Qwen sidecar (documented Era B path — not Spark)

# On H200: warm Qwen3.5-9B+mmproj on loopback :${PORT} (gpurun / existing recipe)
# On laptop:
bash ops/vision-tunnel.sh <user>@<h200-host> ${PORT}
curl -fsS http://127.0.0.1:${PORT}/v1/models

# Then enable + wire Factory (CPU plane stays local):
bash ops/laptop-qwen9b-sidecar.sh --enable-env
bash ops/laptop-qwen9b-sidecar.sh --wire-factory
bash ops/laptop-qwen9b-sidecar.sh --prove

# Rollback:
bash ops/laptop-qwen9b-sidecar.sh --disable-env
bash ops/laptop-qwen9b-sidecar.sh --unwire-factory
# Ctrl-C the vision-tunnel SSH session
EOF
    ;;
  prove) prove ;;
  prove-failsoft) prove_failsoft ;;
esac
