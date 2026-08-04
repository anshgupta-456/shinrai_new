#!/usr/bin/env bash
# ws-product-spark-cutover.sh — opt-in WS product-plane Spark cutover helper.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Default deploy/product/docker-compose.yml stays on llm-embed/llm-rerank.
# This script only prints / validates / optionally applies the OVERRIDE file.
#
# Usage (WS, from repo root):
#   bash ops/ws-product-spark-cutover.sh            # print recipe + validate files
#   bash ops/ws-product-spark-cutover.sh --print-env
#   bash ops/ws-product-spark-cutover.sh --up        # compose up gbrain + core-be (needs Docker)
#   bash ops/ws-product-spark-cutover.sh --down      # recreate without override (rollback)
#
# Requires: Spark reachable at host.docker.internal:8900 (H200 tunnel or co-hosted).
# Requires: SHINRAI_SPARK_TOKEN in env (or ~/.shinrai/spark-cutover.env).
# Does NOT start B1–B6 SessionDB/moat.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

BASE="deploy/product/docker-compose.yml"
OVR="deploy/product/docker-compose.spark-cutover.yml"
ENV_FILE="${SHINRAI_SPARK_CUTOVER_ENV_FILE:-$HOME/.shinrai/spark-cutover.env}"
TOKEN="${SHINRAI_SPARK_TOKEN:-shinrai-h200-cutover-lab}"

MODE=print
for arg in "$@"; do
  case "$arg" in
    --print-env) MODE=print-env ;;
    --up) MODE=up ;;
    --down) MODE=down ;;
    -h|--help)
      sed -n '2,20p' "$0"
      exit 0
      ;;
  esac
done

die() { echo "ERROR: $*" >&2; exit 1; }

[[ -f "$BASE" ]] || die "missing $BASE"
[[ -f "$OVR" ]] || die "missing $OVR"

echo "WS PRODUCT SPARK CUTOVER (opt-in)"
echo "  base=$BASE"
echo "  override=$OVR"
echo "  token_set=$([ -n "${SHINRAI_SPARK_TOKEN:-}" ] && echo yes || echo "default-lab")"

# Sanity: override must pin spark backends and must NOT claim genius swap.
if ! grep -q 'SHINRAI_EMBED_BACKEND: spark' "$OVR"; then
  die "$OVR missing SHINRAI_EMBED_BACKEND: spark"
fi
if ! grep -q 'SHINRAI_RERANK_BACKEND: spark' "$OVR"; then
  die "$OVR missing SHINRAI_RERANK_BACKEND: spark"
fi
if grep -qiE 'SHINRAI_AGENT_RUNTIME|llm-genius|HERMES' "$OVR"; then
  die "$OVR must not touch Hermes/genius runtime"
fi
echo "[ok] override shape (embed/rerank spark only)"

print_env() {
  if [[ -f "$ENV_FILE" ]]; then
    echo "# from $ENV_FILE"
    cat "$ENV_FILE"
  else
    echo "# no $ENV_FILE — emitting defaults"
    SHINRAI_SPARK_URL=http://host.docker.internal:8900 \
      SIL_PRODUCT_OCR_URL="${SIL_PRODUCT_OCR_URL:-}" \
      bash "$ROOT/ops/h200-spark-product-cutover-env.sh" | sed \
        -e 's|http://127.0.0.1:8900|http://host.docker.internal:8900|g' \
        -e 's|http://127.0.0.1:9010|http://host.docker.internal:9011|g' \
        -e 's|http://127.0.0.1:8209|http://ingest:8209|g' \
        -e 's|http://127.0.0.1:8210|http://gbrain:8210|g'
  fi
  echo "SHINRAI_SPARK_TOKEN=${TOKEN}"
  echo "SHINRAI_SPARK_URL=${SHINRAI_SPARK_URL:-http://host.docker.internal:8900}"
}

case "$MODE" in
  print-env)
    print_env
    ;;
  up)
    export SHINRAI_SPARK_TOKEN="$TOKEN"
    export SHINRAI_SPARK_URL="${SHINRAI_SPARK_URL:-http://host.docker.internal:8900}"
    echo "[up] docker compose -f $BASE -f $OVR up -d --force-recreate gbrain gbrain-factory core-be"
    docker compose -f "$BASE" -f "$OVR" up -d --force-recreate gbrain gbrain-factory core-be
    echo "WS_SPARK_CUTOVER_UP_OK"
    ;;
  down)
    echo "[down] recreate without override (rollback to llm-embed/llm-rerank)"
    docker compose -f "$BASE" up -d --force-recreate gbrain gbrain-factory core-be
    echo "WS_SPARK_CUTOVER_ROLLBACK_OK"
    ;;
  *)
    echo
    echo "Recipe (do NOT flip default compose — always pass -f override):"
    echo "  export SHINRAI_SPARK_TOKEN=<lab-or-prod-token>"
    echo "  # Spark must be on host :8900 (tunnel or local)"
    echo "  docker compose -f $BASE -f $OVR up -d --force-recreate gbrain gbrain-factory core-be"
    echo
    echo "Or: bash ops/ws-product-spark-cutover.sh --up"
    echo "Rollback: bash ops/ws-product-spark-cutover.sh --down"
    echo
    echo "Laptop FE API smoke (no Next required):"
    echo "  npx tsx ops/h200-fe-cutover-smoke.ts"
    echo
    echo "WS_SPARK_CUTOVER_VALIDATE_OK"
    ;;
esac
