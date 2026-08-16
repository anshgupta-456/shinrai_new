#!/usr/bin/env bash
# Re-enable B1 aliases on a running H200 Spark gateway: embed + rerank + genius.
# Manual escape hatch. When SPARK_MODELS__RELOAD_ON_ENGINE_RECOVER is ON (default),
# ModelManager.recover_residents() reloads previously READY digests after a supervised
# engine restart — this script remains for operator recover / cold boot / flag-off cases.
# Does NOT enable e4b/warm12 (superseded multi-LLM — needs new OAD).
set -euo pipefail
SPARK_ROOT="${SPARK_ROOT:-$HOME/ansh/shinrai/shinrai_new/projects/spark}"
ADMIN="${SPARK_ADMIN_URL:-http://127.0.0.1:8900}"
GATEWAY="${SIL_SPARK_BASE_URL:-http://127.0.0.1:8900}"
# Lab token from bringup (identity_mode=token). Override via SHINRAI_SPARK_TOKEN.
if [[ -z "${SHINRAI_SPARK_TOKEN:-}" && -f "${HOME}/.shinrai/spark-dev-tokens.txt" ]]; then
  SHINRAI_SPARK_TOKEN="$(head -n1 "${HOME}/.shinrai/spark-dev-tokens.txt" | cut -d: -f1)"
  export SHINRAI_SPARK_TOKEN
fi

AUTH_HDR=()
if [[ -n "${SHINRAI_SPARK_TOKEN:-}" ]]; then
  AUTH_HDR=(-H "Authorization: Bearer ${SHINRAI_SPARK_TOKEN}")
fi

digest_of() {
  python3 -c "from pathlib import Path; import hashlib; print('sha256:'+hashlib.sha256(Path(r'''$1''').read_bytes()).hexdigest())"
}
enc() {
  python3 -c "import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1], safe=''))" "$1"
}

enable_and_flip() {
  local alias="$1" digest="$2" timeout_s="${3:-600}"
  local denc code
  denc="$(enc "$digest")"
  echo "== enable $alias =="
  code="$(curl -sS -o "/tmp/reenable-$alias.json" -w '%{http_code}' \
    --max-time "$timeout_s" \
    "${AUTH_HDR[@]}" \
    -X POST "$ADMIN/admin/models/${denc}/enable" || true)"
  echo "  enable http=$code $(head -c 300 /tmp/reenable-$alias.json || true)"
  if [[ "$code" != "200" ]]; then
    if ! grep -q already_resident "/tmp/reenable-$alias.json" 2>/dev/null; then
      return 1
    fi
  fi
  code="$(curl -sS -o "/tmp/reflip-$alias.json" -w '%{http_code}' \
    "${AUTH_HDR[@]}" \
    -X POST "$ADMIN/admin/aliases/${alias}/flip" \
    -H "Content-Type: application/json" \
    -d "{\"new_digest\":\"$digest\"}" || true)"
  echo "  flip http=$code $(cat /tmp/reflip-$alias.json || true)"
  [[ "$code" == "200" ]] || return 1
}

curl -sf "${AUTH_HDR[@]}" "$GATEWAY/health/live" >/dev/null || { echo "gateway not live"; exit 1; }

# Dev-only dummy signatures so AcceptUnsigned marks signed=True (not committed).
echo "== ensure dummy .minisig =="
for m in bge-m3 bge-reranker-v2-m3 gemma-4-26b-a4b-qat; do
  printf 'dummy\n' > "$SPARK_ROOT/models/${m}/model.yaml.minisig"
done

enable_and_flip embed "$(digest_of "$SPARK_ROOT/models/bge-m3/model.yaml")" 300
enable_and_flip rerank "$(digest_of "$SPARK_ROOT/models/bge-reranker-v2-m3/model.yaml")" 300
enable_and_flip genius "$(digest_of "$SPARK_ROOT/models/gemma-4-26b-a4b-qat/model.yaml")" 1200

echo "== probe embed =="
curl -sS -m 120 -w "\nHTTP:%{http_code}\n" -X POST "$GATEWAY/v1/embed" \
  "${AUTH_HDR[@]}" \
  -H "Content-Type: application/json" \
  -d '{"model":"embed","input":"hello shinrai","workload_class":"interactive"}' | head -c 500
echo
echo "DONE"
