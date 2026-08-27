#!/usr/bin/env bash
# laptop-factory-cutover-up.sh — bring Factory CAD CPU plane (:8420/:8421/:8422).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Era B: Factory CAD stays on laptop/appliance CPU — never Spark.
# Uses deploy/product/docker-compose.factory-cad.yml (standalone; no product secrets).
#
# Usage (repo root, Git Bash):
#   bash ops/laptop-factory-cutover-up.sh            # status
#   bash ops/laptop-factory-cutover-up.sh --up       # build + start
#   bash ops/laptop-factory-cutover-up.sh --down     # stop + remove
#   bash ops/laptop-factory-cutover-up.sh --prove    # health + /samples
#
# Prerequisites: Docker engine running; optional genius :8910 tunnel for QA/designer.
# Core: set SHINRAI_FACTORY_URL=http://127.0.0.1:8420 (cutover env fragment does this).
# Matrix: docs/implementation/product-ws-to-spark-local-matrix.md
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

COMPOSE_FILE="deploy/product/docker-compose.factory-cad.yml"
COMPOSE=(docker compose -f "$COMPOSE_FILE")
MODE=status

for arg in "$@"; do
  case "$arg" in
    --up) MODE=up ;;
    --down) MODE=down ;;
    --prove) MODE=prove ;;
    --status) MODE=status ;;
    -h|--help)
      sed -n '2,20p' "$0"
      exit 0
      ;;
    *)
      echo "ERROR: unknown arg: $arg" >&2
      exit 1
      ;;
  esac
done

die() { echo "ERROR: $*" >&2; exit 1; }
log() { printf '[factory-cad] %s\n' "$*"; }

[[ -f "$COMPOSE_FILE" ]] || die "missing $COMPOSE_FILE"

need_docker() {
  command -v docker >/dev/null 2>&1 || die "docker not on PATH"
  docker info >/dev/null 2>&1 || die "Docker engine not running — start Docker Desktop, then retry"
}

port_health() {
  local port="$1" name="$2"
  if curl -fsS --max-time 3 "http://127.0.0.1:${port}/health" >/dev/null 2>&1; then
    log "OK ${name} :${port}/health"
    return 0
  fi
  log "DOWN ${name} :${port}/health"
  return 1
}

prove() {
  local fail=0
  port_health 8420 factory-api || fail=1
  port_health 8421 factory-render || fail=1
  port_health 8422 factory-compile || fail=1
  if [[ "$fail" -eq 0 ]]; then
    local samples
    samples="$(curl -fsS --max-time 10 "http://127.0.0.1:8420/samples" || true)"
    if echo "$samples" | grep -q 'sample_count\|samples'; then
      log "OK /samples"
      echo "$samples" | head -c 400
      echo
    else
      log "WARN /samples unexpected body"
      fail=1
    fi
  fi
  if [[ "$fail" -ne 0 ]]; then
    die "FACTORY_CAD_PROVE_FAIL"
  fi
  echo "LAPTOP_FACTORY_CAD_PROVE_OK"
}

status() {
  need_docker
  "${COMPOSE[@]}" ps || true
  port_health 8420 factory-api || true
  port_health 8421 factory-render || true
  port_health 8422 factory-compile || true
  echo "SHINRAI_FACTORY_URL should be http://127.0.0.1:8420 for Core on host"
}

case "$MODE" in
  up)
    need_docker
    # Avoid mesh window clash on :8422 (TRELLIS) — warn only
    if docker ps --format '{{.Ports}}' 2>/dev/null | grep -q '8422'; then
      if ! docker ps --filter name=shinrai-factory-compile --format '{{.Names}}' | grep -q .; then
        log "WARN: something else may be bound on :8422 (mesh window?) — compile may fail to bind"
      fi
    fi
    # Prefer cutover genius token if present
    if [[ -f "${SHINRAI_SPARK_CUTOVER_ENV_FILE:-$HOME/.shinrai/spark-cutover.env}" ]]; then
      # shellcheck disable=SC1090
      set -a
      # shellcheck source=/dev/null
      source "${SHINRAI_SPARK_CUTOVER_ENV_FILE:-$HOME/.shinrai/spark-cutover.env}" || true
      set +a
    elif [[ -n "${USERPROFILE:-}" && -f "$USERPROFILE/.shinrai/spark-cutover.env" ]]; then
      set -a
      # shellcheck source=/dev/null
      source "$USERPROFILE/.shinrai/spark-cutover.env" || true
      set +a
    fi
    export SHINRAI_BE_GENIUS_URL="${SHINRAI_BE_GENIUS_URL:-http://host.docker.internal:8910/v1}"
    # Host cutover fragment uses 127.0.0.1 (correct for Core/Hermes on laptop).
    # Inside Docker, loopback is the container — rewrite to host gateway.
    rewrite_docker_host() {
      local v="${1:-}"
      v="${v//127.0.0.1/host.docker.internal}"
      v="${v//localhost/host.docker.internal}"
      printf '%s' "$v"
    }
    export SHINRAI_BE_GENIUS_URL="$(rewrite_docker_host "$SHINRAI_BE_GENIUS_URL")"
    FACTORY_VLM="$(rewrite_docker_host "${FACTORY_QWEN9B_VL_URL:-${SHINRAI_FACTORY_VISION_URL:-http://host.docker.internal:8083/v1}}")"
    export FACTORY_QWEN9B_VL_URL="$FACTORY_VLM"
    export FACTORY_GENIUS_URL="$(rewrite_docker_host "${FACTORY_GENIUS_URL:-$FACTORY_VLM}")"
    export FACTORY_QA_URL="$(rewrite_docker_host "${FACTORY_QA_URL:-$FACTORY_VLM}")"
    export FACTORY_DESIGNER_URL="$(rewrite_docker_host "${FACTORY_DESIGNER_URL:-$FACTORY_VLM}")"
    export FACTORY_CONDUCTOR_URL="$(rewrite_docker_host "${FACTORY_CONDUCTOR_URL:-$FACTORY_VLM}")"
    export FACTORY_QA_MODEL="${FACTORY_QA_MODEL:-qwen35-9b-vision}"
    export FACTORY_DESIGNER_MODEL="${FACTORY_DESIGNER_MODEL:-qwen35-9b-vision}"
    export FACTORY_CONDUCTOR_MODEL="${FACTORY_CONDUCTOR_MODEL:-qwen35-9b-vision}"
    export FACTORY_INGEST_URL="$(rewrite_docker_host "${FACTORY_INGEST_URL:-http://host.docker.internal:8209}")"
    export SHINRAI_UNLIMITED_OCR_URL="$(rewrite_docker_host "${SHINRAI_UNLIMITED_OCR_URL:-http://host.docker.internal:9010}")"
    export FACTORY_VISION_BACKEND="${FACTORY_VISION_BACKEND:-qwen9b}"
    export FACTORY_WORKER_DEFAULT="${FACTORY_WORKER_DEFAULT:-qwen9b}"
    export FACTORY_VLM_NO_GENIUS_FALLBACK="${FACTORY_VLM_NO_GENIUS_FALLBACK:-1}"
    # Spark factory-vlm (H200 :8083 via tunnel) — default ON for laptop+H200 topology.
    # Legacy :8009 warm path only when SHINRAI_CUTOVER_LEGACY_QWEN8009=1.
    export SHINRAI_SPARK_URL="$(rewrite_docker_host "${SHINRAI_SPARK_URL:-http://host.docker.internal:8900}")"
    export FACTORY_SPARK_URL="$(rewrite_docker_host "${FACTORY_SPARK_URL:-$SHINRAI_SPARK_URL}")"
    if [[ "${SHINRAI_CUTOVER_LEGACY_QWEN8009:-0}" == "1" ]]; then
      export FACTORY_QWEN9B_VL_URL="$(rewrite_docker_host "${FACTORY_QWEN9B_VL_URL:-http://host.docker.internal:8009/v1}")"
      export FACTORY_QWEN_AUTO_WARM="${FACTORY_QWEN_AUTO_WARM:-1}"
      log "LEGACY Qwen :8009 VL=${FACTORY_QWEN9B_VL_URL}"
    else
      export FACTORY_QWEN9B_VL_URL="$(rewrite_docker_host "${FACTORY_QWEN9B_VL_URL:-http://host.docker.internal:8083/v1}")"
      export FACTORY_QWEN9B_DOC_URL="$(rewrite_docker_host "${FACTORY_QWEN9B_DOC_URL:-}")"
      export FACTORY_QWEN_AUTO_WARM="${FACTORY_QWEN_AUTO_WARM:-0}"
      export FACTORY_VISION_BACKEND="${FACTORY_VISION_BACKEND:-qwen9b}"
      export FACTORY_WORKER_DEFAULT="${FACTORY_WORKER_DEFAULT:-qwen9b}"
      export FACTORY_VLM_NO_GENIUS_FALLBACK="${FACTORY_VLM_NO_GENIUS_FALLBACK:-1}"
      export FACTORY_QWEN9B_VL_MODEL="${FACTORY_QWEN9B_VL_MODEL:-qwen35-9b-vision}"
      log "Spark factory-vlm VL=${FACTORY_QWEN9B_VL_URL} SPARK=${FACTORY_SPARK_URL}"
    fi
    if [[ "${SHINRAI_CUTOVER_ENABLE_QWEN:-1}" == "0" ]]; then
      log "WARN SHINRAI_CUTOVER_ENABLE_QWEN=0 ignored for Factory genius (Qwen :8083 is required)"
    fi
    log "FACTORY LLM → ${FACTORY_GENIUS_URL}"
    log "VISION_BACKEND=${FACTORY_VISION_BACKEND:-qwen9b}"
    log "building + starting factory-render factory-compile factory"
    "${COMPOSE[@]}" up -d --build factory-render factory-compile factory
    log "waiting for health..."
    for _ in $(seq 1 60); do
      if curl -fsS --max-time 2 "http://127.0.0.1:8420/health" >/dev/null 2>&1 \
        && curl -fsS --max-time 2 "http://127.0.0.1:8421/health" >/dev/null 2>&1 \
        && curl -fsS --max-time 2 "http://127.0.0.1:8422/health" >/dev/null 2>&1; then
        break
      fi
      sleep 2
    done
    prove
    # Confirm Factory reports Docker-reachable genius host (not container loopback)
    health="$(curl -fsS --max-time 5 "http://127.0.0.1:8420/health" || true)"
    if echo "$health" | grep -q 'host.docker.internal:8083'; then
      log "OK genius_url uses host.docker.internal Qwen :8083"
    elif echo "$health" | grep -q '127.0.0.1:8083'; then
      log "WARN genius_url still loopback inside container — QA/designer may fail until recreate"
    fi
    echo "LAPTOP_FACTORY_CAD_UP_OK"
    echo "Core: export SHINRAI_FACTORY_URL=http://127.0.0.1:8420"
    ;;
  down)
    need_docker
    "${COMPOSE[@]}" down --remove-orphans
    echo "LAPTOP_FACTORY_CAD_DOWN_OK"
    ;;
  prove)
    prove
    ;;
  status)
    status
    ;;
esac
