#!/usr/bin/env bash
# Prove laptop cutover through the Spark SSH tunnel (Core + GBrain clients).
# Prerequisites: ops/h200-spark-laptop-tunnel.sh running; Spark B1 aliases live on H200.
#
# Usage (from repo root, after tunnel is up):
#   export SHINRAI_SPARK_URL=http://127.0.0.1:8900
#   bash ops/h200-spark-laptop-prove.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SPARK="${SHINRAI_SPARK_URL:-http://127.0.0.1:8900}"
OCR="${SIL_PRODUCT_OCR_URL:-http://127.0.0.1:9010/v1/parse}"
ASR="${SHINRAI_ASR_URL:-http://127.0.0.1:8211}"
TOKEN="${SHINRAI_SPARK_TOKEN:?set SHINRAI_SPARK_TOKEN in the environment}"
export SHINRAI_SPARK_TOKEN="$TOKEN"
AUTH_HDR=(-H "Authorization: Bearer ${TOKEN}")

echo "== tunnel health =="
code="$(curl -sS -o /tmp/laptop-spark-ready.json -w '%{http_code}' --max-time 5 \
  "${AUTH_HDR[@]}" "$SPARK/health/ready" || true)"
if [[ "$code" != "200" ]]; then
  echo "FAIL: cannot reach $SPARK/health/ready (http=$code) — start ops/h200-spark-laptop-tunnel.sh first"
  echo "  under token identity, /health/* requires Bearer (SHINRAI_SPARK_TOKEN)"
  head -c 200 /tmp/laptop-spark-ready.json 2>/dev/null || true
  exit 1
fi
head -c 240 /tmp/laptop-spark-ready.json; echo

echo "== spark embed =="
code="$(curl -sS -o /tmp/laptop-spark-embed.json -w '%{http_code}' --max-time 60 \
  -X POST "$SPARK/v1/embed" "${AUTH_HDR[@]}" -H "Content-Type: application/json" \
  -d '{"model":"embed","input":"laptop cutover prove","workload_class":"interactive"}')"
echo "  http=$code dims=$(python3 -c "import json; d=json.load(open('/tmp/laptop-spark-embed.json')); print(d.get('dimensions'), len(d.get('embeddings',[[]] )[0]))" 2>/dev/null || echo '?')"
[[ "$code" == "200" ]]

echo "== spark rerank (no top_n) =="
code="$(curl -sS -o /tmp/laptop-spark-rerank.json -w '%{http_code}' --max-time 60 \
  -X POST "$SPARK/v1/rerank" "${AUTH_HDR[@]}" -H "Content-Type: application/json" \
  -d '{"model":"rerank","query":"cutover","passages":["noise","spark cutover"],"workload_class":"interactive"}')"
echo "  http=$code $(head -c 120 /tmp/laptop-spark-rerank.json)"
[[ "$code" == "200" ]]

echo "== optional OCR/ASR (informational) =="
curl -sS --max-time 5 "${OCR%/v1/parse}/health" 2>/dev/null | head -c 120 || echo "ocr unreachable"
echo
curl -sS --max-time 5 "$ASR/health" 2>/dev/null | head -c 160 || echo "asr unreachable"
echo

if [[ -d "$ROOT/projects/shinrai/brain" ]]; then
  echo "== GBrain spark backends =="
  (
    cd "$ROOT/projects/shinrai/brain"
    export SHINRAI_EMBED_BACKEND=spark SHINRAI_RERANK_BACKEND=spark
    export SHINRAI_EMBED_URL="$SPARK" SHINRAI_RERANK_URL="$SPARK"
    export SHINRAI_SPARK_EMBED_MODEL=embed SHINRAI_SPARK_RERANK_MODEL=rerank
    export SHINRAI_SPARK_TOKEN="$TOKEN"
    if [[ -x .venv/bin/python ]]; then PY=.venv/bin/python
    elif command -v uv >/dev/null; then PY="uv run python"
    else PY=python3
    fi
    $PY - <<'PY'
from shinrai_gbrain.backends import EmbedClient, RerankClient
import os
e = EmbedClient(os.environ["SHINRAI_EMBED_URL"], backend="spark")
mat = e.embed(["laptop tunnel cutover"])
print("gbrain_embed", getattr(mat, "shape", None) or (len(mat), len(mat[0])))
r = RerankClient(os.environ["SHINRAI_RERANK_URL"], backend="spark")
out = r.rerank("cutover", ["noise", "spark cutover", "x"], 2)
assert out is not None and len(out) >= 1, out
print("gbrain_rerank", out)
print("GBRAIN_OK")
PY
  )
fi

if [[ -d "$ROOT/projects/shinrai/BE" ]] && command -v npx >/dev/null; then
  echo "== Core sparkClient =="
  (
    cd "$ROOT/projects/shinrai/BE"
    export SHINRAI_SPARK_URL="$SPARK"
    export SHINRAI_SPARK_TOKEN="$TOKEN"
    unset SHINRAI_LOCAL_FIRST || true
    npx --yes tsx spark-laptop-prove.ts
  )
fi

echo "LAPTOP_CUTOVER_PROVE_OK"
