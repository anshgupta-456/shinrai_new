#!/usr/bin/env bash
set -euo pipefail
set -a
# shellcheck disable=SC1090
source "${HOME}/.shinrai/product.env"
set +a

echo "=== factory runtime from host ==="
code="$(curl -sS -o /dev/null -w '%{http_code}' \
  -H "Authorization: Bearer ${RUNTIME_KEY_FACTORY}" \
  "http://127.0.0.1:8805/v1/models")"
echo "host :8805 models → HTTP ${code}"

echo "=== factory runtime from core-be ==="
docker exec shinrai-core-be node -e '
const url = process.env.SHINRAI_AGENT_RUNTIME_URL_FACTORY;
const key = process.env.SHINRAI_AGENT_RUNTIME_KEY_FACTORY;
fetch(url + "/v1/models", { headers: { Authorization: "Bearer " + key } })
  .then((r) => { console.log("core-be models HTTP", r.status); return r.text(); })
  .then((t) => console.log(t.slice(0, 80)))
  .catch((e) => { console.error("FAIL", e.message); process.exit(1); });
'
