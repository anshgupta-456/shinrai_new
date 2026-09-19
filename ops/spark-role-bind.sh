#!/usr/bin/env bash
# spark role bind <role> <plugin>
# spark role status
# Fail-closed: role_plan on the candidate bindings must succeed before any admin curl;
# rewrite bindings.yaml (+ .bak) only after scan + enable + all matching alias flips return 200.
set -euo pipefail
SPARK_ROOT="${SPARK_ROOT:-$HOME/ansh/shinrai/shinrai_new/projects/spark}"
REPO_ROOT="$(cd "$SPARK_ROOT/../.." && pwd)"
BINDINGS="${SHINRAI_MODEL_BINDINGS:-$REPO_ROOT/deploy/model-plane/bindings.yaml}"
GATEWAY="${SHINRAI_SPARK_BASE_URL:-http://127.0.0.1:8900}"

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
  code="$(curl -sS -o "/tmp/rolebind-enable-$alias.json" -w '%{http_code}' \
    --max-time "$timeout_s" \
    "${AUTH_HDR[@]}" \
    -X POST "$GATEWAY/admin/models/${denc}/enable" || true)"
  echo "  enable http=$code $(head -c 300 /tmp/rolebind-enable-$alias.json || true)"
  if [[ "$code" != "200" ]]; then
    if ! grep -q already_resident "/tmp/rolebind-enable-$alias.json" 2>/dev/null; then
      return 1
    fi
  fi
  code="$(curl -sS -o "/tmp/rolebind-flip-$alias.json" -w '%{http_code}' \
    "${AUTH_HDR[@]}" \
    -X POST "$GATEWAY/admin/aliases/${alias}/flip" \
    -H "Content-Type: application/json" \
    -d "{\"new_digest\":\"$digest\"}" || true)"
  echo "  flip http=$code $(cat /tmp/rolebind-flip-$alias.json || true)"
  [[ "$code" == "200" ]] || return 1
}

run_role_plan() {
  local bindings_path="$1"
  if [[ -x "$SPARK_ROOT/.venv/bin/python" ]]; then
    (cd "$SPARK_ROOT" && "$SPARK_ROOT/.venv/bin/python" scripts/role_plan.py \
      --bindings "$bindings_path" --registry "$SPARK_ROOT/models")
  else
    (cd "$SPARK_ROOT" && uv run python scripts/role_plan.py \
      --bindings "$bindings_path" --registry "$SPARK_ROOT/models")
  fi
}

run_role_bind_write() {
  if [[ -x "$SPARK_ROOT/.venv/bin/python" ]]; then
    (cd "$SPARK_ROOT" && "$SPARK_ROOT/.venv/bin/python" scripts/role_bind_write.py "$@")
  else
    (cd "$SPARK_ROOT" && uv run python scripts/role_bind_write.py "$@")
  fi
}

run_sidecar_bind_write() {
  if [[ -x "$SPARK_ROOT/.venv/bin/python" ]]; then
    (cd "$SPARK_ROOT" && "$SPARK_ROOT/.venv/bin/python" scripts/sidecar_bind_write.py "$@")
  else
    (cd "$SPARK_ROOT" && uv run python scripts/sidecar_bind_write.py "$@")
  fi
}

cmd="${1:-}"
case "$cmd" in
  status)
    [[ -f "$BINDINGS" ]] || { echo "ERROR: bindings missing: $BINDINGS" >&2; exit 1; }
    run_role_plan "$BINDINGS" || exit 2
    ;;
  bind)
    role="${2:?role}"
    plugin="${3:?plugin}"
    [[ -f "$BINDINGS" ]] || { echo "ERROR: bindings missing: $BINDINGS" >&2; exit 1; }
    case "$role" in
      ocr|asr|hermes|ingest|search|render|compile|hermes-education|hermes-factory)
        SIDECARS="${SHINRAI_SIDECAR_REGISTRY:-$REPO_ROOT/deploy/model-plane/sidecars}"
        run_sidecar_bind_write --bindings "$BINDINGS" --role "$role" --plugin "$plugin" \
          --registry "$SIDECARS" || { echo "ERROR: sidecar bind failed for role=$role" >&2; exit 2; }
        echo "OK sidecar bind $role → $plugin (Spark enable skipped)"
        exit 0
        ;;
    esac
    tmp="$(mktemp)"
    trap 'rm -f "$tmp"' EXIT
    # Candidate bindings via with_role path (no ad-hoc YAML schema).
    run_role_bind_write --bindings "$BINDINGS" --role "$role" --plugin "$plugin" --stdout \
      > "$tmp" || exit 2
    PLAN="$(run_role_plan "$tmp")" || exit 2
    export SHINRAI_ROLE_PLAN="$PLAN"
    export SHINRAI_BIND_ROLE="$role"

    # Fail closed if the plan has no steps for this role (before any curl).
    filtered="$(python3 -c '
import json, os
plan = json.loads(os.environ["SHINRAI_ROLE_PLAN"])
role = os.environ["SHINRAI_BIND_ROLE"]
steps = [s for s in plan["steps"] if s["role"] == role]
if not steps:
    raise SystemExit(2)
for step in steps:
    timeout = {"genius": "1200", "factory-vision-12b": "900", "vision": "900"}.get(
        step["role"], "300"
    )
    for alias in step["aliases"]:
        print(alias, step["digest"], timeout)
')" || { echo "ERROR: no plan steps for role=$role" >&2; exit 2; }

    curl -sS "${AUTH_HDR[@]}" -X POST "$GATEWAY/admin/registry/scan" >/dev/null

    while read -r alias digest timeout; do
      [[ -n "$alias" ]] || continue
      enable_and_flip "$alias" "$digest" "$timeout" || exit 1
    done <<< "$filtered"

    cp "$BINDINGS" "$BINDINGS.bak"
    run_role_bind_write --bindings "$BINDINGS" --role "$role" --plugin "$plugin" || exit 1
    ;;
  *)
    echo "usage: $0 status | bind <role> <plugin>" >&2
    exit 2
    ;;
esac
