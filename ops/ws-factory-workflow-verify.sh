#!/usr/bin/env bash
# Factory PixelRAG workflow verify — deps, doc lane smoke, live upload e2e.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Usage (WS):
#   bash ops/ws-factory-workflow-verify.sh
#   bash ops/ws-factory-workflow-verify.sh /path/to/sample.pdf
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
PRODUCT_ENV="${SHINRAI_PRODUCT_ENV:-/home/dev/.shinrai/product.env}"
SAMPLE="${1:-$REPO/projects/shinrai/factory/eval/corpus/handwritten-sketch/images/plate_with_hole.png}"
FACTORY_URL="${FACTORY_URL:-http://127.0.0.1:8420}"
TENANT="${FACTORY_VERIFY_TENANT:-factory-workflow}"

log() { printf '[factory-workflow] %s\n' "$*"; }
die() { log "ERROR: $*"; exit 1; }

check_dep() {
  local name="$1" url="$2"
  if curl -fsS "$url" >/dev/null 2>&1; then
    log "OK $name ($url)"
  else
    die "$name unreachable: $url"
  fi
}

log "=== 1/4 dependency gate ==="
check_dep "factory" "$FACTORY_URL/health"
check_dep "qwen9b" "http://127.0.0.1:8009/v1/models"
check_dep "unlimited-ocr" "http://127.0.0.1:9011/health"
check_dep "ingest" "http://127.0.0.1:8209/health"
check_dep "factory-render" "http://127.0.0.1:8421/health"

log "=== 2/4 pixelrag doc lane smoke ==="
export FACTORY_DOC_LANE=pixelrag
export FACTORY_UNLIMITED_OCR_URL="${SHINRAI_UNLIMITED_OCR_URL:-http://127.0.0.1:9011}"
export FACTORY_QWEN9B_DOC_URL="${FACTORY_QWEN9B_DOC_URL:-http://127.0.0.1:8009/v1}"
bash "$REPO/ops/ws-factory-pixelrag-test.sh" "$SAMPLE"

log "=== 3/4 factory container env ==="
docker inspect shinrai-factory --format '{{range .Config.Env}}{{println .}}{{end}}' \
  | grep -E 'FACTORY_DOC_LANE|FACTORY_PIXELRAG|FACTORY_VISION_BACKEND|FACTORY_QWEN9B' || true

log "=== 4/4 live upload e2e ==="
[[ -f "$SAMPLE" ]] || die "sample missing: $SAMPLE"
JOB_JSON=$(curl -fsS -X POST \
  -H "X-Shinrai-Tenant: $TENANT" \
  -H "X-Shinrai-Product: factory" \
  -F "file=@${SAMPLE};filename=$(basename "$SAMPLE")" \
  "$FACTORY_URL/jobs")
JOB_ID=$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["id"])' "$JOB_JSON")
log "job accepted: $JOB_ID"

DEADLINE=$((SECONDS + 600))
STATUS="extracting"
while (( SECONDS < DEADLINE )); do
  BODY=$(curl -fsS -H "X-Shinrai-Tenant: $TENANT" "$FACTORY_URL/jobs/$JOB_ID")
  STATUS=$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["status"])' "$BODY")
  DOC_LANE=$(python3 -c 'import json,sys; j=json.loads(sys.argv[1]); print(j.get("doc_lane") or "")' "$BODY")
  if [[ "$STATUS" == "ready" || "$STATUS" == "failed" || "$STATUS" == "needs_clarify" ]]; then
    log "terminal status=$STATUS doc_lane=${DOC_LANE:-?}"
    echo "$BODY" | python3 -m json.tool | head -80
    if [[ "$STATUS" == "ready" ]]; then
      curl -fsS -H "X-Shinrai-Tenant: $TENANT" "$FACTORY_URL/jobs/$JOB_ID/stl" -o "/tmp/${JOB_ID}.stl"
      log "STL bytes: $(wc -c < "/tmp/${JOB_ID}.stl")"
      log "WORKFLOW OK"
      exit 0
    fi
  fi
  sleep 3
done
die "job $JOB_ID timed out (last status=$STATUS)"
