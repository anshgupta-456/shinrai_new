#!/usr/bin/env bash
# shinrai-pack-export.sh <sku> --out <dir> [--with-ocr] [--with-asr] [--with-hermes] [--with-ingest] [--with-search] [--with-render] [--with-compile] [--with-all-sidecars]
# Thin wrapper: never starts Spark or inference servers; never curls model ports.
set -euo pipefail
SPARK_ROOT="${SPARK_ROOT:-$HOME/ansh/shinrai/shinrai_new/projects/spark}"
REPO_ROOT="$(cd "$SPARK_ROOT/../.." && pwd)"
SKU="${1:?usage: $0 <sku> --out <dir> [--with-ocr|--with-asr|--with-hermes|--with-ingest|--with-search|--with-render|--with-compile|--with-all-sidecars]}"
shift

OUT=""
EXTRA=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --out)
      OUT="${2:?--out requires a directory}"
      shift 2
      ;;
    --with-ocr|--with-asr|--with-hermes|--with-ingest|--with-search|--with-render|--with-compile|--with-all-sidecars)
      EXTRA+=("$1")
      shift
      ;;
    *)
      echo "usage: $0 <sku> --out <dir> [--with-ocr|--with-asr|--with-hermes|--with-ingest|--with-search|--with-render|--with-compile|--with-all-sidecars]" >&2
      exit 2
      ;;
  esac
done
[[ -n "$OUT" ]] || { echo "usage: $0 <sku> --out <dir> [--with-ocr|--with-asr|--with-hermes|--with-ingest|--with-search|--with-render|--with-compile|--with-all-sidecars]" >&2; exit 2; }

BINDINGS="${SHINRAI_MODEL_BINDINGS:-$REPO_ROOT/deploy/model-plane/bindings.yaml}"
PACKS="$REPO_ROOT/deploy/model-plane/packs"
PACK="$PACKS/${SKU}.yaml"
REGISTRY="${SHINRAI_MODEL_REGISTRY:-$SPARK_ROOT/models}"
SIDECARS="${SHINRAI_SIDECAR_REGISTRY:-$REPO_ROOT/deploy/model-plane/sidecars}"

[[ -f "$PACK" ]] || { echo "ERROR: pack missing: $PACK" >&2; exit 1; }
[[ -f "$BINDINGS" ]] || { echo "ERROR: bindings missing: $BINDINGS" >&2; exit 1; }

run_pack_export() {
  if [[ -x "$SPARK_ROOT/.venv/bin/python" ]]; then
    (cd "$SPARK_ROOT" && "$SPARK_ROOT/.venv/bin/python" scripts/pack_export.py "$@")
  else
    (cd "$SPARK_ROOT" && uv run python scripts/pack_export.py "$@")
  fi
}

run_pack_export \
  --pack "$PACK" \
  --bindings "$BINDINGS" \
  --packs-dir "$PACKS" \
  --registry "$REGISTRY" \
  --sidecar-registry "$SIDECARS" \
  --out "$OUT" \
  "${EXTRA[@]+"${EXTRA[@]}"}"
