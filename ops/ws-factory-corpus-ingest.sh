#!/usr/bin/env bash
# ws-factory-corpus-ingest.sh — ingest AIテストデータ PDFs into Factory Files (GBrain + blob).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Usage (WS, as dev, with valid JWT in FACTORY_INGEST_TOKEN):
#   export FACTORY_INGEST_TOKEN="$(… login …)"
#   bash ops/ws-factory-corpus-ingest.sh /mnt/e/ai/datasets/factory/ai-test-data
#
# Mac via API:
#   export SHINRAI_API=https://shinrai-api.shristyverse.com
#   export FACTORY_INGEST_TOKEN=…
#   bash ops/ws-factory-corpus-ingest.sh output/factory-datasets/ai-test-data

set -euo pipefail

DATASET="${1:-/mnt/e/ai/datasets/factory/ai-test-data}"
API="${SHINRAI_API:-https://shinrai-api.shristyverse.com}"
TOKEN="${FACTORY_INGEST_TOKEN:-}"

if [[ -z "$TOKEN" ]]; then
  echo "FACTORY_INGEST_TOKEN required (factory-scoped JWT)" >&2
  exit 1
fi

if [[ ! -f "$DATASET/manifest.json" ]]; then
  echo "missing manifest: $DATASET/manifest.json" >&2
  exit 1
fi

ingest_one() {
  local pdf="$1"
  local name
  name="$(basename "$pdf")"
  echo "[ingest] $name …"
  curl -sfS -X POST \
    -H "Authorization: Bearer $TOKEN" \
    -H "x-shinrai-product: factory" \
    -H "Content-Type: application/octet-stream" \
    --data-binary "@$pdf" \
    "${API}/agent/ingest?filename=$(python3 -c "import urllib.parse; print(urllib.parse.quote('${name}'))")" \
    | python3 -c "import sys,json; d=json.load(sys.stdin); print('  →', d.get('file_id','?'), 'chunks', d.get('chunks_indexed', d.get('chunks','?')))"
}

count=0
while IFS= read -r rel; do
  pdf="$DATASET/$rel"
  if [[ -f "$pdf" ]]; then
    ingest_one "$pdf" || echo "  WARN failed: $pdf" >&2
    count=$((count + 1))
  fi
done < <(python3 - <<PY
import json
from pathlib import Path
m = json.loads(Path("$DATASET/manifest.json").read_text())
for s in m.get("samples", []):
    print(s.get("path") or f"{s['tier']}/{s['filename']}")
PY
)

echo "Done: $count PDFs submitted to Factory Files ingest."
