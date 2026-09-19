#!/usr/bin/env bash
# shinrai-pack-import.sh <archive-dir> [--overlay-only] [--cutover-env <path>]
# Fail-closed import only: never starts Spark or inference servers; never curls model ports.
#
# Full import (H200): plugins + bindings.yaml + overlay.env next to bindings
# (the pack pin on the inference plane). Sidecar plugins under archive/sidecars/
# land in SHINRAI_SIDECAR_REGISTRY (default deploy/model-plane/sidecars).
# --overlay-only (laptop Core): upsert SHINRAI_ALLOWED_PRODUCTS into the Spark
# cutover env — ~/.shinrai/spark-cutover.env — no weights. There is no Product WS.
# --cutover-env overrides the cutover env path (tests / unusual layouts).
set -euo pipefail
SPARK_ROOT="${SPARK_ROOT:-$HOME/ansh/shinrai/shinrai_new/projects/spark}"
REPO_ROOT="$(cd "$SPARK_ROOT/../.." && pwd)"
ARCHIVE="${1:?usage: $0 <archive-dir> [--overlay-only] [--cutover-env <path>]}"
shift || true

OVERLAY_ONLY=0
CUTOVER_ENV=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --overlay-only)
      OVERLAY_ONLY=1
      shift
      ;;
    --cutover-env)
      CUTOVER_ENV="${2:?--cutover-env requires a path}"
      shift 2
      ;;
    *)
      echo "usage: $0 <archive-dir> [--overlay-only] [--cutover-env <path>]" >&2
      exit 2
      ;;
  esac
done

BINDINGS="${SHINRAI_MODEL_BINDINGS:-$REPO_ROOT/deploy/model-plane/bindings.yaml}"
REGISTRY="${SHINRAI_MODEL_REGISTRY:-$SPARK_ROOT/models}"
SIDECARS="${SHINRAI_SIDECAR_REGISTRY:-$REPO_ROOT/deploy/model-plane/sidecars}"

[[ -d "$ARCHIVE" ]] || { echo "ERROR: archive missing: $ARCHIVE" >&2; exit 1; }

if [[ -z "$CUTOVER_ENV" && -n "${SHINRAI_SPARK_CUTOVER_ENV_FILE:-}" ]]; then
  CUTOVER_ENV="$SHINRAI_SPARK_CUTOVER_ENV_FILE"
fi
if [[ -z "$CUTOVER_ENV" && -f "${HOME}/.shinrai/spark-cutover.env" ]]; then
  CUTOVER_ENV="${HOME}/.shinrai/spark-cutover.env"
fi
if [[ -z "$CUTOVER_ENV" && -n "${USERPROFILE:-}" && -f "${USERPROFILE}/.shinrai/spark-cutover.env" ]]; then
  CUTOVER_ENV="${USERPROFILE}/.shinrai/spark-cutover.env"
fi

run_pack_import() {
  if [[ -x "$SPARK_ROOT/.venv/bin/python" ]]; then
    (cd "$SPARK_ROOT" && "$SPARK_ROOT/.venv/bin/python" scripts/pack_import.py "$@")
  else
    (cd "$SPARK_ROOT" && uv run python scripts/pack_import.py "$@")
  fi
}

ARGS=(
  --archive "$ARCHIVE"
  --registry "$REGISTRY"
  --bindings "$BINDINGS"
  --sidecar-registry "$SIDECARS"
)
if [[ -n "$CUTOVER_ENV" ]]; then
  ARGS+=(--cutover-env "$CUTOVER_ENV")
fi
if [[ "$OVERLAY_ONLY" -eq 1 ]]; then
  ARGS+=(--overlay-only)
fi

run_pack_import "${ARGS[@]}"
