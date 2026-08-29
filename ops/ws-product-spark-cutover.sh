#!/usr/bin/env bash
# ws-product-spark-cutover.sh — WS/laptop Docker product-plane → Spark/H200 cutover.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Applies deploy/product/docker-compose.spark-cutover.yml (genius OpenAI :8910 +
# Spark embed/rerank + Factory → genius; fast-lane collapsed).
#
# Usage (from repo root):
#   bash ops/ws-product-spark-cutover.sh            # print recipe + validate
#   bash ops/ws-product-spark-cutover.sh --print-env
#   bash ops/ws-product-spark-cutover.sh --up        # compose up (needs Docker)
#   bash ops/ws-product-spark-cutover.sh --down      # stop laptop services (Spark stays on H200)
#
# Requires: Spark :8900 + genius OpenAI proxy :8910 reachable at host.docker.internal
#   (H200 tunnel — see ops/h200-laptop-cutover-up.sh).
# Matrix: docs/implementation/product-ws-to-spark-local-matrix.md
set -euo pipefail

# AUTH BOUNDARY — KNOWN GAP (K-032). This script launches core-be, so it is a
# Core entry point, but it is NOT yet inside the boundary:
#   * its Compose call bypasses shinrai_core_compose, because the env file here
#     is the cutover OVERLAY (spark-cutover.env), not the validated product.env;
#   * it therefore also has no clean-launcher re-exec.
# Both are recorded as named exceptions in ops/tests/core-auth-boundary.test.mjs
# (KNOWN_BYPASS), which fails if a NEW bypass appears and requires the list to
# shrink as they are closed. Closing this one is a redesign of how the cutover
# overlay relates to the Core contract — not a restore — and needs a live run.

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

BASE="deploy/product/docker-compose.yml"
OVR="deploy/product/docker-compose.spark-cutover.yml"
ENV_FILE="${SHINRAI_SPARK_CUTOVER_ENV_FILE:-$HOME/.shinrai/spark-cutover.env}"
TOKEN="${SHINRAI_SPARK_TOKEN:?set SHINRAI_SPARK_TOKEN in the environment}"

MODE=print
for arg in "$@"; do
  case "$arg" in
    --print-env) MODE=print-env ;;
    --up) MODE=up ;;
    --down) MODE=down ;;
    -h|--help)
      sed -n '2,22p' "$0"
      exit 0
      ;;
  esac
done

die() { echo "ERROR: $*" >&2; exit 1; }

[[ -f "$BASE" ]] || die "missing $BASE"
[[ -f "$OVR" ]] || die "missing $OVR"

echo "PRODUCT SPARK/H200 CUTOVER"
echo "  base=$BASE"
echo "  override=$OVR"
echo "  token_set=$([ -n "${SHINRAI_SPARK_TOKEN:-}" ] && echo yes || echo "default-lab")"

if ! grep -q 'SHINRAI_EMBED_BACKEND: spark' "$OVR"; then
  die "$OVR missing SHINRAI_EMBED_BACKEND: spark"
fi
if ! grep -q 'SHINRAI_RERANK_BACKEND: spark' "$OVR"; then
  die "$OVR missing SHINRAI_RERANK_BACKEND: spark"
fi
if ! grep -q '8910' "$OVR"; then
  die "$OVR missing genius OpenAI proxy :8910"
fi
if grep -vE '^\s*#' "$OVR" | grep -qiE 'llm-genius|llm-qwopus|llm-qwen9b|llm-embed|llm-rerank'; then
  die "$OVR must not reference llm-stack service DNS (use host.docker.internal Spark/proxy)"
fi
# M1: optional-off keys must be present so base-compose defaults cannot leak in
for key in SHINRAI_FASTLANE_URL SHINRAI_QWEN9B_DOC_URL FACTORY_QWEN9B_VL_URL FACTORY_QWEN9B_DOC_URL; do
  grep -q "$key:" "$OVR" || die "$OVR missing M1 hygiene key: $key"
done
grep -q 'FACTORY_VISION_BACKEND:.*qwen9b' "$OVR" || die "$OVR must default FACTORY_VISION_BACKEND to qwen9b (Factory genius = Qwen)"
grep -q '8083' "$OVR" || die "$OVR missing Factory Qwen factory-vlm :8083"
grep -q 'SHINRAI_ALLOWED_PRODUCTS:' "$OVR" || die "$OVR missing SHINRAI_ALLOWED_PRODUCTS (pack overlay pin)"
echo "[ok] override shape (spark embed/rerank + Core genius :8910 + Factory Qwen :8083 + pack SKU pin)"

print_env() {
  if [[ -f "$ENV_FILE" ]]; then
    echo "# from $ENV_FILE"
    cat "$ENV_FILE"
  else
    echo "# no $ENV_FILE — emitting defaults (Docker host.docker.internal rewrite)"
    SHINRAI_SPARK_URL=http://host.docker.internal:8900 \
      SHINRAI_GENIUS_URL=http://host.docker.internal:8910/v1 \
      SIL_PRODUCT_OCR_URL="${SIL_PRODUCT_OCR_URL:-http://host.docker.internal:9010/v1/parse}" \
      bash "$ROOT/ops/h200-spark-product-cutover-env.sh" | sed \
        -e 's|http://127.0.0.1:8900|http://host.docker.internal:8900|g' \
        -e 's|http://127.0.0.1:8910|http://host.docker.internal:8910|g' \
        -e 's|http://127.0.0.1:9010|http://host.docker.internal:9010|g' \
        -e 's|http://127.0.0.1:8211|http://host.docker.internal:8211|g' \
        -e 's|http://127.0.0.1:8209|http://ingest:8209|g' \
        -e 's|http://127.0.0.1:8210|http://gbrain:8210|g'
  fi
  echo "SHINRAI_SPARK_TOKEN=${TOKEN}"
  echo "SHINRAI_SPARK_URL=${SHINRAI_SPARK_URL:-http://host.docker.internal:8900}"
  echo "SHINRAI_BE_GENIUS_URL=${SHINRAI_BE_GENIUS_URL:-http://host.docker.internal:8910/v1}"
}

case "$MODE" in
  print-env)
    print_env
    ;;
  up)
    export SHINRAI_SPARK_TOKEN="$TOKEN"
    export SHINRAI_SPARK_URL="${SHINRAI_SPARK_URL:-http://host.docker.internal:8900}"
    export SHINRAI_BE_GENIUS_URL="${SHINRAI_BE_GENIUS_URL:-http://host.docker.internal:8910/v1}"
    export SHINRAI_SPARK_CUTOVER_ENV_FILE="$ENV_FILE"
    # M1: scrub host-env leaks of Era A optional URLs unless explicitly re-enabled
    if [[ "${SHINRAI_CUTOVER_ENABLE_FASTLANE:-0}" != "1" ]]; then
      export SHINRAI_BE_FASTLANE_URL=""
      export SHINRAI_FASTLANE_URL=""
    fi
    if [[ "${SHINRAI_CUTOVER_ENABLE_QWEN:-0}" != "1" ]]; then
      export SHINRAI_QWEN9B_DOC_URL=""
      export FACTORY_QWEN9B_DOC_URL=""
    fi
    export FACTORY_QWEN9B_VL_URL="${FACTORY_QWEN9B_VL_URL:-http://host.docker.internal:8083/v1}"
    export FACTORY_VISION_BACKEND="${FACTORY_VISION_BACKEND:-qwen9b}"
    export FACTORY_WORKER_DEFAULT="${FACTORY_WORKER_DEFAULT:-qwen9b}"
    export FACTORY_GENIUS_URL="${FACTORY_GENIUS_URL:-http://host.docker.internal:8083/v1}"
    export FACTORY_QA_URL="${FACTORY_QA_URL:-http://host.docker.internal:8083/v1}"
    export FACTORY_DESIGNER_URL="${FACTORY_DESIGNER_URL:-http://host.docker.internal:8083/v1}"
    export FACTORY_CONDUCTOR_URL="${FACTORY_CONDUCTOR_URL:-http://host.docker.internal:8083/v1}"
    export FACTORY_VLM_NO_GENIUS_FALLBACK="${FACTORY_VLM_NO_GENIUS_FALLBACK:-1}"
    if [[ -f "$ENV_FILE" ]]; then
      bash "$ROOT/ops/h200-spark-product-cutover-env.sh" --scrub "$ENV_FILE" || true
    fi
    bash "$ROOT/ops/h200-spark-product-cutover-env.sh" --apply
    OVERLAY="${SHINRAI_PACK_OVERLAY:-$ROOT/deploy/model-plane/overlay.env}"
    if [[ -f "$OVERLAY" ]]; then
      # shellcheck disable=SC1090
      set -a
      source "$OVERLAY"
      set +a
    fi
    echo "[up] ensuring compose networks (empty llm-stack-net is fine — no WS GPU)"
    docker network inspect shinrai-net >/dev/null 2>&1 || docker network create shinrai-net
    docker network inspect llm-stack-net >/dev/null 2>&1 || docker network create llm-stack-net
    echo "[up] docker compose -f $BASE -f $OVR up -d --force-recreate gbrain gbrain-factory core-be factory"
    docker compose -f "$BASE" -f "$OVR" up -d --force-recreate gbrain gbrain-factory core-be factory
    echo "WS_SPARK_CUTOVER_UP_OK"
    ;;
  down)
    echo "[down] stop Spark-cutover product plane (inference stays on H200; no llm-stack)"
    docker compose -f "$BASE" -f "$OVR" stop gbrain gbrain-factory core-be factory || true
    echo "SPARK_CUTOVER_STOPPED"
    ;;
  *)
    echo
    echo "Recipe:"
    echo "  # H200: bash ops/h200-server-bringup.sh && bash ops/h200-genius-openai-proxy.sh --background"
    echo "  # Laptop tunnel: bash ops/h200-laptop-cutover-up.sh"
    echo "  export SHINRAI_SPARK_TOKEN=<lab-or-prod-token>"
    echo "  bash ops/ws-product-spark-cutover.sh --up"
    echo
    echo "Stop (no Product WS rollback): bash ops/ws-product-spark-cutover.sh --down"
    echo "Matrix: docs/implementation/product-ws-to-spark-local-matrix.md"
    echo
    echo "WS_SPARK_CUTOVER_VALIDATE_OK"
    ;;
esac
