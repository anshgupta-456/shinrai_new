#!/usr/bin/env bash
# h200-multidomain-128gb-stress.sh — whole-appliance Corporate+Education+Factory
# stress / capacity harness against laptop + H200 Spark (128GB physical ceiling).
#
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Usage (from repo root, Git Bash / WSL / Linux):
#   bash ops/h200-multidomain-128gb-stress.sh
#   bash ops/h200-multidomain-128gb-stress.sh --dry-run
#   bash ops/h200-multidomain-128gb-stress.sh --prove-plane
#   bash ops/h200-multidomain-128gb-stress.sh --pressure
#   bash ops/h200-multidomain-128gb-stress.sh --ceiling
#   WORKLOAD_INTENSITY=HEAVY SPARK_PRESSURE_CONCURRENCY=256 bash ops/h200-multidomain-128gb-stress.sh --ceiling
#
# Does NOT change Spark budget/residency/admission policy.
# Does NOT force Linux OOM. Stops at protective admission, OOM risk, or max concurrency.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PYTHON:-python3}"
CUTOVER="${SHINRAI_CUTOVER_ENV:-$HOME/.shinrai/spark-cutover.env}"
BE_ENV="${SHINRAI_BE_ENV:-$ROOT/projects/shinrai/BE/.env}"
MODE="full"
for arg in "$@"; do
  case "$arg" in
    --dry-run) MODE="dry-run" ;;
    --prove-plane) MODE="prove-plane" ;;
    --pressure) MODE="pressure" ;;
    --concurrency) MODE="concurrency" ;;
    --ceiling) MODE="ceiling" ;;
    --help|-h)
      sed -n '1,30p' "$0"
      exit 0
      ;;
  esac
done

load_env_file() {
  local f="$1"
  [[ -f "$f" ]] || return 0
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%$'\r'}"
    [[ -z "$line" || "$line" == \#* ]] && continue
    [[ "$line" != *=* ]] && continue
    local k="${line%%=*}"
    local v="${line#*=}"
    k="$(echo "$k" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')"
    v="$(echo "$v" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')"
    if [[ "$v" == \"*\" && "$v" == *\" ]]; then v="${v:1:${#v}-2}"; fi
    if [[ "$v" == \'*\' && "$v" == *\' ]]; then v="${v:1:${#v}-2}"; fi
    # Do not clobber an already-exported value.
    if [[ -z "${!k+x}" ]]; then
      export "$k=$v"
    fi
  done < "$f"
}

echo "== load env (values not printed) =="
load_env_file "$CUTOVER"
load_env_file "$BE_ENV"

export CORE_URL="${CORE_URL:-http://127.0.0.1:3001}"
export FACTORY_URL="${FACTORY_URL:-http://127.0.0.1:8420}"
export SPARK_URL="${SPARK_URL:-${SHINRAI_SPARK_URL:-http://127.0.0.1:8900}}"
export INGEST_URL="${INGEST_URL:-${SHINRAI_INGEST_URL:-http://127.0.0.1:8209}}"
export GBRAIN_URL="${GBRAIN_URL:-${SHINRAI_BRAIN_URL:-http://127.0.0.1:8210}}"
export OCR_URL="${OCR_URL:-${SHINRAI_UNLIMITED_OCR_URL:-http://127.0.0.1:9010}}"
export PADDLE_URL="${PADDLE_URL:-http://127.0.0.1:8829}"
export FACTORY_VLM_URL="${FACTORY_VLM_URL:-http://127.0.0.1:8083}"
export SHINRAI_SPARK_TOKEN="${SHINRAI_SPARK_TOKEN:?set SHINRAI_SPARK_TOKEN in the environment}"
export MAX_TOTAL_CONCURRENCY="${MAX_TOTAL_CONCURRENCY:-16}"
export PHYSICAL_MEMORY_CEILING_GB="${PHYSICAL_MEMORY_CEILING_GB:-128}"
export ARTIFACTS_ROOT="${ARTIFACTS_ROOT:-$ROOT/artifacts/multidomain-128gb}"
export REPO_ROOT="$ROOT"
export HARNESS_MODE="$MODE"
export PYTHONUNBUFFERED="${PYTHONUNBUFFERED:-1}"
export WORKLOAD_INTENSITY="${WORKLOAD_INTENSITY:-HEAVY}"
export RESOURCE_SAMPLE_INTERVAL="${RESOURCE_SAMPLE_INTERVAL:-1}"
export SPARK_PRESSURE_CONCURRENCY="${SPARK_PRESSURE_CONCURRENCY:-256}"
export HARD_PHYSICAL_STOP_AVAILABLE_BYTES="${HARD_PHYSICAL_STOP_AVAILABLE_BYTES:-536870912}"
export MEASUREMENT_HOST_IS_CLIENT="${MEASUREMENT_HOST_IS_CLIENT:-1}"
export ENFORCE_HOST_PHYSICAL_STOP="${ENFORCE_HOST_PHYSICAL_STOP:-0}"
export SPARK_HOLD_S="${SPARK_HOLD_S:-28}"
export SPARK_REQ_TIMEOUT_S="${SPARK_REQ_TIMEOUT_S:-300}"
export SKIP_HEAVY_DOMAIN_RAMPS="${SKIP_HEAVY_DOMAIN_RAMPS:-0}"
if [[ "$MODE" == "ceiling" ]]; then
  export SPARK_HOLD_NO_CONSUME="${SPARK_HOLD_NO_CONSUME:-1}"
  export RESOURCE_SAMPLE_INTERVAL="${RESOURCE_SAMPLE_INTERVAL:-0.5}"
fi

if [[ "$MODE" != "prove-plane" && "$MODE" != "ceiling" && -z "${SUPABASE_JWT_SECRET:-}" ]]; then
  echo "ERROR: SUPABASE_JWT_SECRET not set (needed to mint synthetic stress JWTs)." >&2
  echo "Export it or put it in $CUTOVER / $BE_ENV." >&2
  exit 2
fi

need() {
  local name="$1" url="$2"
  if curl -sf --max-time 8 "$url" >/dev/null; then
    echo "[ok] $name"
  else
    echo "[FAIL] $name ($url)" >&2
    return 1
  fi
}

echo "== preflight =="
fail=0
need "core" "$CORE_URL/health" || fail=1
need "factory" "$FACTORY_URL/health" || fail=1
need "spark-ready" "$SPARK_URL/health/ready" || fail=1
need "ingest" "$INGEST_URL/health" || fail=1
need "gbrain" "$GBRAIN_URL/health" || fail=1
need "unlimited-ocr" "$OCR_URL/health" || fail=1
need "paddle" "$PADDLE_URL/health" || fail=1
# factory-vlm may be COLD/ABSENT — health on :8083 is best-effort
if curl -sf --max-time 5 "$FACTORY_VLM_URL/health" >/dev/null; then
  echo "[ok] factory-vlm-port"
else
  echo "[warn] factory-vlm :8083 not healthy (may cold-promote under Spark)"
fi
if [[ "$fail" -ne 0 ]]; then
  echo "ERROR: preflight failed — refuse to stress an incomplete appliance." >&2
  exit 1
fi

echo "== launch python harness (mode=$MODE) =="
exec "$PY" "$ROOT/ops/h200-multidomain-128gb-stress.py"
