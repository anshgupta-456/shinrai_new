#!/usr/bin/env bash
# ws-product-smoke.sh — post-deploy health + brain index/search against live embed/rerank.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/mnt/d/projects/shinrai-ws}"
ENV_FILE="${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}"

check() {
  local name="$1" url="$2"
  local tries="${3:-1}"
  local i=1
  while [[ $i -le $tries ]]; do
    if curl -fsS "$url" >/dev/null 2>&1; then
      echo "OK  $name"
      return 0
    fi
    sleep 2
    i=$((i + 1))
  done
  echo "FAIL $name ($url)" >&2
  exit 1
}

check "llm-genius"  "http://127.0.0.1:8003/health"
check "llm-embed"   "http://127.0.0.1:8220/health"
check "llm-rerank"  "http://127.0.0.1:8221/health"
check "ingest"      "http://127.0.0.1:8209/health" 15
check "asr"         "http://127.0.0.1:8211/health" 30
check "gbrain"      "http://127.0.0.1:8210/health"
check "core-be"     "http://127.0.0.1:3001/health"
check "core-fe"     "http://127.0.0.1:3137/login"

# Brain live index + search (proves embed/rerank wiring on llm-stack-net).
IDX=$(curl -fsS -X POST "http://127.0.0.1:8210/index" \
  -H 'Content-Type: application/json' \
  -d '{
    "tenant_id":"tenant-corp-0001",
    "product":"corporate",
    "document_id":"smoke-doc-1",
    "title":"Smoke Policy",
    "source_kind":"text",
    "chunks":[{"index":0,"content":"個人情報保護法 requires consent before transfer.","char_start":0,"char_end":40,"page_start":1,"page_end":1}]
  }')
echo "OK  gbrain /index → $IDX"

SRCH=$(curl -fsS -X POST "http://127.0.0.1:8210/search" \
  -H 'Content-Type: application/json' \
  -d '{
    "tenant_id":"tenant-corp-0001",
    "product":"corporate",
    "query":"consent transfer",
    "top_k":3
  }')
echo "OK  gbrain /search → $(echo "$SRCH" | head -c 200)…"

if [[ -f "$ENV_FILE" ]]; then
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  PORT="${RUNTIME_PORT_CORPORATE:-8801}"
  check "runtime-corporate" "http://127.0.0.1:${PORT}/health"
fi

echo "ws-product-smoke: ALL GREEN"
