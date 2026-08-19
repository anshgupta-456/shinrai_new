#!/usr/bin/env bash
# shinrai-pack-import.sh <archive-dir>
# Fail-closed import only: never starts Spark or inference servers; never curls model ports.
set -euo pipefail
SPARK_ROOT="${SPARK_ROOT:-$HOME/ansh/shinrai/shinrai_new/projects/spark}"
REPO_ROOT="$(cd "$SPARK_ROOT/../.." && pwd)"
ARCHIVE="${1:?usage: $0 <archive-dir>}"

BINDINGS="${SHINRAI_MODEL_BINDINGS:-$REPO_ROOT/deploy/model-plane/bindings.yaml}"
REGISTRY="${SHINRAI_MODEL_REGISTRY:-$SPARK_ROOT/models}"

[[ -d "$ARCHIVE" ]] || { echo "ERROR: archive missing: $ARCHIVE" >&2; exit 1; }

run_pack_import() {
  if [[ -x "$SPARK_ROOT/.venv/bin/python" ]]; then
    (cd "$SPARK_ROOT" && "$SPARK_ROOT/.venv/bin/python" scripts/pack_import.py "$@")
  else
    (cd "$SPARK_ROOT" && uv run python scripts/pack_import.py "$@")
  fi
}

run_pack_import \
  --archive "$ARCHIVE" \
  --registry "$REGISTRY" \
  --bindings "$BINDINGS"
