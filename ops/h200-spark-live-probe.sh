#!/usr/bin/env bash
set -euo pipefail
SPARK="${SHINRAI_SPARK_URL:-http://127.0.0.1:8900}"
echo "SPARK=$SPARK"
echo "=== health/ready ==="
curl -sS -m 5 "$SPARK/health/ready"; echo
echo "=== embed ==="
curl -sS -m 60 -w "\nHTTP:%{http_code}\n" -X POST "$SPARK/v1/embed" \
  -H "Content-Type: application/json" \
  -d '{"model":"embed","input":"hello shinrai","workload_class":"interactive"}' | head -c 800
echo
echo "=== rerank ==="
curl -sS -m 60 -w "\nHTTP:%{http_code}\n" -X POST "$SPARK/v1/rerank" \
  -H "Content-Type: application/json" \
  -d '{"model":"rerank","query":"revenue","passages":["quarterly revenue grew","weather is sunny"],"workload_class":"interactive"}' | head -c 800
echo
echo "=== generate (sse head) ==="
curl -sS -m 60 -N -X POST "$SPARK/v1/generate" \
  -H "Content-Type: application/json" \
  -H "Accept: text/event-stream" \
  -d '{"model":"generate","prompt":"Say OK.","max_tokens":8,"stream":true,"workload_class":"interactive"}' | head -c 600
echo
