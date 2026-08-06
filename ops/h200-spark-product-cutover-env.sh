#!/usr/bin/env bash
# Emit product-plane env for Spark/H200 + laptop cutover (FULL — not retrieval-only).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Usage:
#   source <(bash ops/h200-spark-product-cutover-env.sh)     # export into shell
#   bash ops/h200-spark-product-cutover-env.sh               # print fragment
#   bash ops/h200-spark-product-cutover-env.sh --apply       # append missing keys to ~/.shinrai/spark-cutover.env
#
# Prerequisites on H200: bash ops/h200-server-bringup.sh && bash ops/h200-genius-openai-proxy.sh --background
# Laptop tunnel must forward 8900/8910/9010/8211/8209 (see ops/h200-spark-laptop-tunnel.sh).
#
# Defaults:
#   - Genius OpenAI → :8910 proxy (Hermes/BE/Factory) — NOT bare Spark /v1/generate
#   - Fast-lane COLLAPSED (unset) → genius fallback (B1 law)
#   - Embed/rerank → Spark :8900
#   - OCR/ASR → H200 siblings via tunnel
set -euo pipefail

GATEWAY="${SHINRAI_SPARK_URL:-http://127.0.0.1:8900}"
GENIUS_OPENAI="${SHINRAI_GENIUS_URL:-http://127.0.0.1:8910/v1}"
# Laptop+tunnel → H200 bare OCR :9010. WS compose publish remains :9011.
OCR_HOST="${SIL_PRODUCT_OCR_URL:-http://127.0.0.1:9010/v1/parse}"
ASR_HOST="${SHINRAI_ASR_URL:-http://127.0.0.1:8211}"
CUTOVER_TOKEN="${SHINRAI_SPARK_TOKEN:-shinrai-h200-cutover-lab}"
OUT_FILE="${SHINRAI_SPARK_CUTOVER_ENV_FILE:-$HOME/.shinrai/spark-cutover.env}"
APPLY=0
for arg in "$@"; do
  case "$arg" in
    --apply) APPLY=1 ;;
    -h|--help)
      sed -n '2,22p' "$0"
      exit 0
      ;;
  esac
done

fragment() {
  cat <<EOF
# Spark + H200 product cutover — genius OpenAI proxy + retrieval + OCR/ASR
# Matrix: docs/implementation/product-ws-to-spark-local-matrix.md
SHINRAI_SPARK_URL=${GATEWAY}
SHINRAI_SPARK_EMBED_MODEL=embed
SHINRAI_SPARK_RERANK_MODEL=rerank
# Must match H200 ~/.shinrai/spark-dev-tokens.txt when H200_SPARK_TOKEN_IDENTITY=1
SHINRAI_SPARK_TOKEN=${CUTOVER_TOKEN}
SHINRAI_SPARK_TOKEN_MAP={"tenant-corp":{"token":"${CUTOVER_TOKEN}","spark_tenant":"dev-tenant"}}
SHINRAI_EMBED_URL=${GATEWAY}
SHINRAI_EMBED_BACKEND=spark
SHINRAI_RERANK_URL=${GATEWAY}
SHINRAI_RERANK_BACKEND=spark
# Genius OpenAI (Hermes / BE llm.ts / Factory QA) — authenticated proxy, not WS :8003
SHINRAI_GENIUS_URL=${GENIUS_OPENAI}
SHINRAI_BE_GENIUS_URL=${GENIUS_OPENAI}
SHINRAI_GENIUS_MODEL=${SHINRAI_GENIUS_MODEL:-shinrai-genius}
# Bearer for OpenAI clients (Hermes custom provider + BE llm.ts)
OPENAI_API_KEY=${CUTOVER_TOKEN}
SHINRAI_GENIUS_API_KEY=${CUTOVER_TOKEN}
# Fast-lane COLLAPSED — B1 max_llm_residents=1 (do not set SHINRAI_FASTLANE_URL)
# Product OCR ≠ Spark /v1/ocr (P5-C4)
SIL_PRODUCT_OCR_URL=${OCR_HOST}
SHINRAI_UNLIMITED_OCR_URL=${SHINRAI_UNLIMITED_OCR_URL:-http://127.0.0.1:9010}
SHINRAI_ASR_URL=${ASR_HOST}
SHINRAI_INGEST_URL=${SHINRAI_INGEST_URL:-http://127.0.0.1:8209}
SHINRAI_BRAIN_URL=${SHINRAI_BRAIN_URL:-http://127.0.0.1:8210}
# Factory → same genius proxy; conductor collapses to genius; Qwen optional H200 sidecar
FACTORY_GENIUS_URL=${GENIUS_OPENAI}
FACTORY_QA_URL=${GENIUS_OPENAI}
FACTORY_DESIGNER_URL=${GENIUS_OPENAI}
FACTORY_CONDUCTOR_URL=${GENIUS_OPENAI}
FACTORY_CONDUCTOR_MODEL=${SHINRAI_GENIUS_MODEL:-shinrai-genius}
FACTORY_UNLIMITED_OCR_URL=${SHINRAI_UNLIMITED_OCR_URL:-http://127.0.0.1:9010}
# Optional Qwen9B on H200 (unset = Pipeline A / Unlimited-OCR fail-soft)
# FACTORY_QWEN9B_VL_URL=http://127.0.0.1:8009/v1
# FACTORY_VISION_BACKEND=qwen9b
# Optional laptop local-first (B1–B6 strangler) — requires SHINRAI_DATA_ROOT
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
