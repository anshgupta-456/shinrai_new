#!/usr/bin/env bash
set -euo pipefail
SPARK_ROOT="${SPARK_ROOT:-$HOME/ansh/shinrai/shinrai_new/projects/spark}"
ADMIN=http://127.0.0.1:8900
GATEWAY=http://127.0.0.1:8900
GENIUS_D="$(python3 -c "from pathlib import Path; import hashlib; print('sha256:'+hashlib.sha256(Path(r'''$SPARK_ROOT/models/gemma-4-26b-a4b-qat/model.yaml''').read_bytes()).hexdigest())")"
echo "flip genius -> $GENIUS_D"
curl -sS -w "\nHTTP:%{http_code}\n" -X POST "$ADMIN/admin/aliases/genius/flip" \
  -H "Content-Type: application/json" \
  -d "{\"new_digest\":\"$GENIUS_D\"}"
echo
echo "== generate genius =="
curl -sS -m 180 -N -X POST "$GATEWAY/v1/generate" \
  -H "Content-Type: application/json" \
  -H "Accept: text/event-stream" \
  -d '{"model":"genius","prompt":"Reply with exactly: OK","max_tokens":8,"stream":true,"workload_class":"interactive"}' | head -c 800
echo
