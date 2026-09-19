#!/usr/bin/env bash
# Re-enable B1 aliases on a running H200 Spark gateway: embed + rerank + genius.
# Manual escape hatch. When SPARK_MODELS__RELOAD_ON_ENGINE_RECOVER is ON (default),
# ModelManager.recover_residents() reloads previously READY digests after a supervised
# engine restart — this script remains for operator recover / cold boot / flag-off cases.
# Does NOT enable e4b/warm12 (superseded multi-LLM — needs new OAD).
# Digests and plugin dirs come from role_plan.py + bindings.yaml (no hardcoded plugins).
set -euo pipefail
SPARK_ROOT="${SPARK_ROOT:-$HOME/ansh/shinrai/shinrai_new/projects/spark}"
REPO_ROOT="$(cd "$SPARK_ROOT/../.." && pwd)"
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

BINDINGS="${SHINRAI_MODEL_BINDINGS:-$REPO_ROOT/deploy/model-plane/bindings.yaml}"
[[ -f "$BINDINGS" ]] || { echo "ERROR: bindings missing: $BINDINGS"; exit 1; }
if [[ -x "$SPARK_ROOT/.venv/bin/python" ]]; then
  SPARK_PY="$SPARK_ROOT/.venv/bin/python"
  PLAN_JSON="$(cd "$SPARK_ROOT" && "$SPARK_PY" scripts/role_plan.py --bindings "$BINDINGS" --registry "$SPARK_ROOT/models")" \
    || { echo "ERROR: role plan failed"; exit 1; }
else
  PLAN_JSON="$(cd "$SPARK_ROOT" && uv run python scripts/role_plan.py --bindings "$BINDINGS" --registry "$SPARK_ROOT/models")" \
    || { echo "ERROR: role plan failed"; exit 1; }
fi
export SHINRAI_ROLE_PLAN="$PLAN_JSON"
python3 -c 'import json, os, sys
try:
    plan = json.loads(os.environ["SHINRAI_ROLE_PLAN"])
except json.JSONDecodeError as e:
    sys.stderr.write("ERROR: SHINRAI_ROLE_PLAN is not JSON: %s\n" % e)
    sys.exit(1)
if not isinstance(plan, dict) or "steps" not in plan:
    sys.stderr.write("ERROR: SHINRAI_ROLE_PLAN missing steps\n")
    sys.exit(1)
' || exit 1

# Dev-only dummy signatures so AcceptUnsigned marks signed=True (not committed).
echo "== ensure dummy .minisig =="
PLUGIN_LIST="$(python3 -c '
import json, os
plan = json.loads(os.environ["SHINRAI_ROLE_PLAN"])
seen = set()
for step in plan["steps"]:
    p = step["plugin"]
    if p not in seen:
        seen.add(p)
        print(p)
')" || { echo "ERROR: SHINRAI_ROLE_PLAN is not JSON"; exit 1; }
while read -r plugin; do
  [[ -n "$plugin" ]] || continue
  printf 'dummy\n' > "$SPARK_ROOT/models/${plugin}/model.yaml.minisig"
done <<< "$PLUGIN_LIST"

FLIP_LIST="$(python3 -c '
import json, os
plan = json.loads(os.environ["SHINRAI_ROLE_PLAN"])
for step in plan["steps"]:
    timeout = "1200" if step["role"] == "genius" else "300"
    for alias in step["aliases"]:
        print(alias, step["digest"], timeout)
')" || { echo "ERROR: SHINRAI_ROLE_PLAN is not JSON"; exit 1; }
while read -r alias digest timeout; do
  [[ -n "$alias" ]] || continue
  enable_and_flip "$alias" "$digest" "$timeout" || exit 1
done <<< "$FLIP_LIST"

echo "== probe embed =="
curl -sS -m 120 -w "\nHTTP:%{http_code}\n" -X POST "$GATEWAY/v1/embed" \
  "${AUTH_HDR[@]}" \
  -H "Content-Type: application/json" \
  -d '{"model":"embed","input":"hello shinrai","workload_class":"interactive"}' | head -c 500
echo
echo "DONE"
