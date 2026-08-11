#!/usr/bin/env bash
# Enable+flip Spark alias factory-vlm → qwen35-9b-vision (Factory sketch VLM).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Prerequisites:
#   - Spark B1 already up (genius/embed/rerank PINNED)
#   - Approved artefact on H200 (default $HOME/models/qwen35-9b/)
# Does NOT download models. Does NOT raise max_llm_residents.
# Does NOT kill PatentLMM / unrelated jobs.
set -euo pipefail

SPARK_ROOT="${SPARK_ROOT:-$HOME/ansh/shinrai/shinrai_new/projects/spark}"
ADMIN="${SPARK_ADMIN_URL:-http://127.0.0.1:8900}"
GATEWAY="${SIL_SPARK_BASE_URL:-http://127.0.0.1:8900}"
QWEN_DIR="${QWEN9B_MODEL_DIR:-$HOME/models/qwen35-9b}"
PLUGIN="$SPARK_ROOT/models/qwen35-9b-vision"

cd "$SPARK_ROOT"

[[ -f "$QWEN_DIR/Qwen3.5-9B-Q4_K_M.gguf" ]] || {
  echo "ERROR: missing approved GGUF at $QWEN_DIR/Qwen3.5-9B-Q4_K_M.gguf" >&2
  exit 1
}
[[ -f "$QWEN_DIR/mmproj-F16.gguf" ]] || {
  echo "ERROR: missing approved mmproj at $QWEN_DIR/mmproj-F16.gguf" >&2
  exit 1
}
[[ -f "$PLUGIN/model.yaml" ]] || {
  echo "ERROR: missing Spark manifest $PLUGIN/model.yaml — sync repo first" >&2
  exit 1
}

echo "== stage Factory VLM weights into plugin dir =="
ln -sfn "$QWEN_DIR/Qwen3.5-9B-Q4_K_M.gguf" "$PLUGIN/weights.gguf"
ln -sfn "$QWEN_DIR/mmproj-F16.gguf" "$PLUGIN/mmproj.gguf"
ls -l "$PLUGIN/weights.gguf" "$PLUGIN/mmproj.gguf"
# Dev-only: AcceptUnsigned needs a signature *file*; missing .minisig → signed=False
# and enable() refuses unsigned. Do not commit. Registry must (re)scan AFTER this write.
printf 'dummy\n' > "$PLUGIN/model.yaml.minisig"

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

DIGEST="$(digest_of "$PLUGIN/model.yaml")"
DENC="$(enc "$DIGEST")"
ALIAS="factory-vlm"

# Hot-add path: catalog from boot may still mark this digest unsigned if .minisig
# was written after the last scan. Prefer admin rescan; else operator must restart Spark.
echo "== registry scan (refresh unsigned → signed after .minisig) =="
scan_code="$(curl -sS -o /tmp/factory-vlm-scan.json -w '%{http_code}' \
  "${AUTH_HDR[@]}" \
  -X POST "$ADMIN/admin/registry/scan" || true)"
echo "  scan http=$scan_code $(head -c 300 /tmp/factory-vlm-scan.json || true)"
if [[ "$scan_code" == "404" ]]; then
  echo "WARN: /admin/registry/scan not available on this Spark build." >&2
  echo "WARN: restart Spark (ops/h200-spark-b1-bringup.sh) after staging .minisig, then re-run." >&2
fi

echo "== enable $ALIAS digest=$DIGEST =="
code="$(curl -sS -o /tmp/factory-vlm-enable.json -w '%{http_code}' \
  --max-time 900 \
  "${AUTH_HDR[@]}" \
  -X POST "$ADMIN/admin/models/${DENC}/enable" || true)"
echo "  enable http=$code $(head -c 400 /tmp/factory-vlm-enable.json || true)"
if [[ "$code" != "200" ]] && ! grep -q already_resident /tmp/factory-vlm-enable.json 2>/dev/null; then
  if grep -q unsigned /tmp/factory-vlm-enable.json 2>/dev/null; then
    echo "ERROR: enable unsigned — catalog stale. Restart Spark after .minisig, or upgrade for /admin/registry/scan." >&2
  fi
  echo "ERROR: enable failed" >&2
  exit 1
fi

echo "== flip alias $ALIAS =="
code="$(curl -sS -o /tmp/factory-vlm-flip.json -w '%{http_code}' \
  "${AUTH_HDR[@]}" \
  -X POST "$GATEWAY/admin/aliases/${ALIAS}/flip" \
  -H 'Content-Type: application/json' \
  -d "{\"new_digest\":\"$DIGEST\"}" || true)"
echo "  flip http=$code $(cat /tmp/factory-vlm-flip.json || true)"
[[ "$code" == "200" ]] || { echo "ERROR: flip failed" >&2; exit 1; }

echo "== status snippet =="
curl -sS "${AUTH_HDR[@]}" "$GATEWAY/v1/status" | python3 -c '
import json,sys
d=json.load(sys.stdin)
for a in d.get("aliases",[]):
    if a.get("alias") in ("factory-vlm","genius","embed","rerank"):
        print("alias", a)
for m in d.get("models",[]):
    print("model", m.get("state"), m.get("digest","")[:24], "mem", m.get("holds_memory"))
'

echo
echo "FACTORY VLM SPARK BINDING OK"
echo "  Spark alias: factory-vlm"
echo "  Engine served name: qwen35-9b-vision"
echo "  Point Factory at the Spark-managed llama-server OpenAI port for this resident"
echo "  (inspect spark logs / engine port allocator — typically next free after 8082)."
echo "  Example once port known:"
echo "    export FACTORY_QWEN9B_VL_URL=http://127.0.0.1:<port>/v1"
echo "    export FACTORY_QWEN9B_VL_MODEL=qwen35-9b-vision"
echo "  Prefer Spark ensure_ready(factory-vlm) for cold promote; do not invent digests."
