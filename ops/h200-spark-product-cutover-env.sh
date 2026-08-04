#!/usr/bin/env bash
# Emit product-plane env for Spark compute cutover (Core + GBrain + local-first).
# Opt-in only — default WS product plane stays llm-embed/llm-rerank until this is sourced.
#
# Usage:
#   source <(bash ops/h200-spark-product-cutover-env.sh)     # export into shell
#   bash ops/h200-spark-product-cutover-env.sh               # print fragment
#   bash ops/h200-spark-product-cutover-env.sh --apply       # append missing keys to ~/.shinrai/spark-cutover.env
#
# Laptop Core against H200 (Spark binds loopback-only — tunnel required):
#   bash ops/h200-spark-laptop-tunnel.sh          # or PowerShell ssh -L (see script header)
#   source <(bash ops/h200-spark-product-cutover-env.sh)
#   bash ops/h200-spark-laptop-prove.sh
#   export SHINRAI_SPARK_URL=http://127.0.0.1:8900
#   export SIL_PRODUCT_OCR_URL=http://127.0.0.1:9010/v1/parse   # H200 bare via tunnel
#   # WS host OCR publish instead: http://127.0.0.1:9011/v1/parse
#
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
set -euo pipefail

GATEWAY="${SHINRAI_SPARK_URL:-http://127.0.0.1:8900}"
# Laptop+tunnel → H200 bare OCR :9010. WS compose publish remains :9011.
OCR_HOST="${SIL_PRODUCT_OCR_URL:-http://127.0.0.1:9010/v1/parse}"
CUTOVER_TOKEN="${SHINRAI_SPARK_TOKEN:-shinrai-h200-cutover-lab}"
OUT_FILE="${SHINRAI_SPARK_CUTOVER_ENV_FILE:-$HOME/.shinrai/spark-cutover.env}"
APPLY=0
for arg in "$@"; do
  case "$arg" in
    --apply) APPLY=1 ;;
    -h|--help)
      sed -n '2,20p' "$0"
      exit 0
      ;;
  esac
done

fragment() {
  cat <<EOF
# Spark product cutover — retrieval auxiliaries + Core SparkClient (not Hermes genius swap)
SHINRAI_SPARK_URL=${GATEWAY}
SHINRAI_SPARK_EMBED_MODEL=embed
SHINRAI_SPARK_RERANK_MODEL=rerank
# Must match H200 ~/.shinrai/spark-dev-tokens.txt when H200_SPARK_TOKEN_IDENTITY=1 (bringup default)
SHINRAI_SPARK_TOKEN=${CUTOVER_TOKEN}
SHINRAI_SPARK_TOKEN_MAP={"tenant-corp":{"token":"${CUTOVER_TOKEN}","spark_tenant":"dev-tenant"}}
SHINRAI_EMBED_URL=${GATEWAY}
SHINRAI_EMBED_BACKEND=spark
SHINRAI_RERANK_URL=${GATEWAY}
SHINRAI_RERANK_BACKEND=spark
# Product OCR ≠ Spark /v1/ocr (P5-C4)
SIL_PRODUCT_OCR_URL=${OCR_HOST}
# Laptop Core → tunneled H200 ingest + local GBrain (override on WS compose)
SHINRAI_INGEST_URL=${SHINRAI_INGEST_URL:-http://127.0.0.1:8209}
SHINRAI_BRAIN_URL=${SHINRAI_BRAIN_URL:-http://127.0.0.1:8210}
SHINRAI_UNLIMITED_OCR_URL=${SHINRAI_UNLIMITED_OCR_URL:-http://127.0.0.1:9010}
# Optional laptop local-first (B1–B3 strangler) — requires SHINRAI_DATA_ROOT
# SHINRAI_LOCAL_FIRST=1
# SHINRAI_DATA_ROOT=\$HOME/.shinrai/workspaces
EOF
}

if [[ "$APPLY" -eq 1 ]]; then
  mkdir -p "$(dirname "$OUT_FILE")"
  if [[ -f "$OUT_FILE" ]] && grep -q '^SHINRAI_SPARK_URL=' "$OUT_FILE" 2>/dev/null; then
    echo "already present: $OUT_FILE (not overwritten)"
  else
    fragment >>"$OUT_FILE"
    echo "wrote $OUT_FILE"
  fi
  exit 0
fi

fragment
