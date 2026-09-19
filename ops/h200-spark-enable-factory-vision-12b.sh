#!/usr/bin/env bash
# Enable+flip Spark role factory-vision-12b (default plugin gemma-4-12b-it).
# Replace later: bash ops/spark-role-bind.sh bind factory-vision-12b <plugin-dir>
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Prerequisites:
#   - Spark B1 up (genius/embed/rerank)
#   - bash ops/h200-stage-gemma12b-for-spark.sh already run
#   - Spark build supports auxiliary WARM residency (same class as factory-vlm)
# Does NOT raise max_llm_residents. Does NOT kill unrelated GPU jobs.
#
# After success, laptop:
#   FACTORY_12B_PLANE=spark
#   FACTORY_12B_VISION_URL=http://127.0.0.1:8900/v1
#   FACTORY_12B_VISION_MODEL=factory-vision
#   FACTORY_12B_AUTO_WARM=0
#
# Run ON H200:
#   bash ops/h200-spark-enable-factory-vision-12b.sh
#   bash ops/h200-spark-enable-factory-vision-12b.sh <plugin-dir-name>
set -euo pipefail

SPARK_ROOT="${SPARK_ROOT:-$HOME/ansh/shinrai/shinrai_new/projects/spark}"
ADMIN="${SPARK_ADMIN_URL:-http://127.0.0.1:8900}"
GATEWAY="${SIL_SPARK_BASE_URL:-http://127.0.0.1:8900}"
PLUGIN_NAME="${1:-gemma-4-12b-it}"
PLUGIN="$SPARK_ROOT/models/${PLUGIN_NAME}"
# Dual aliases match aliases_for(factory-vision-12b): Spark name + engine served_name.
ALIASES=(factory-vision-12b factory-vision)

cd "$SPARK_ROOT"

[[ -f "$PLUGIN/model.yaml" ]] || { echo "ERROR: missing $PLUGIN/model.yaml" >&2; exit 1; }
[[ -L "$PLUGIN/weights.gguf" || -f "$PLUGIN/weights.gguf" ]] || {
  echo "ERROR: weights not staged — run ops/h200-stage-gemma12b-for-spark.sh first" >&2
  exit 1
}
[[ -L "$PLUGIN/mmproj.gguf" || -f "$PLUGIN/mmproj.gguf" ]] || {
  echo "ERROR: mmproj not staged — run ops/h200-stage-gemma12b-for-spark.sh first" >&2
  exit 1
}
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

echo "== registry scan =="
scan_code="$(curl -sS -o /tmp/fv12-scan.json -w '%{http_code}' \
  "${AUTH_HDR[@]}" -X POST "$ADMIN/admin/registry/scan" || true)"
echo "  scan http=$scan_code $(head -c 300 /tmp/fv12-scan.json || true)"

echo "== enable digest=$DIGEST =="
code="$(curl -sS -o /tmp/fv12-enable.json -w '%{http_code}' \
  --max-time 900 \
  "${AUTH_HDR[@]}" \
  -X POST "$ADMIN/admin/models/${DENC}/enable" || true)"
echo "  enable http=$code $(head -c 500 /tmp/fv12-enable.json || true)"
if [[ "$code" != "200" ]] && ! grep -q already_resident /tmp/fv12-enable.json 2>/dev/null; then
  if grep -qiE 'max_llm_residents|resident' /tmp/fv12-enable.json 2>/dev/null; then
    echo "ERROR: Spark refused residency (still treating 12B as LLM slot)." >&2
    echo "Keep FACTORY_12B_PLANE=sidecar until auxiliary warm for this plugin is accepted." >&2
  fi
  echo "ERROR: enable failed" >&2
  exit 1
fi

echo "== flip aliases ${ALIASES[*]} =="
for ALIAS in "${ALIASES[@]}"; do
  code="$(curl -sS -o /tmp/fv12-flip.json -w '%{http_code}' \
    "${AUTH_HDR[@]}" \
    -X POST "$GATEWAY/admin/aliases/${ALIAS}/flip" \
    -H 'Content-Type: application/json' \
    -d "{\"new_digest\":\"$DIGEST\"}" || true)"
  echo "  flip $ALIAS http=$code $(cat /tmp/fv12-flip.json || true)"
  [[ "$code" == "200" ]] || { echo "ERROR: flip failed for $ALIAS — alias may need registry declare first" >&2; exit 1; }
done

echo
echo "OK — Spark aliases factory-vision-12b + factory-vision"
echo "Laptop cutover:"
echo "  FACTORY_12B_PLANE=spark"
echo "  FACTORY_12B_VISION_URL=http://127.0.0.1:8900/v1"
echo "  FACTORY_12B_VISION_MODEL=factory-vision"
echo "  FACTORY_12B_AUTO_WARM=0"
echo "Then stop the :8005 sidecar when ready (optional)."
