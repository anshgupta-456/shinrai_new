#!/usr/bin/env bash
# ws-factory-datasets-fetch.sh — build + fetch FACTORY eval datasets on WS E:
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Layout:
#   /mnt/e/ai/datasets/factory/handwritten-sketch/  — synth dimensioned sketches + manifest
#   /mnt/e/ai/datasets/factory/trocr-engineering/   — Zenodo CC-BY-4.0 dimension OCR crops
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
DEST="${FACTORY_DATASET_DEST:-/mnt/e/ai/datasets/factory}"
ZENODO_URL="${FACTORY_TROCR_ZENODO:-https://zenodo.org/api/records/17954161/files/data.zip/content}"
TROCR_DIR="$DEST/trocr-engineering"
SKETCH_DIR="$DEST/handwritten-sketch"
AI_TEST_DIR="$DEST/ai-test-data"
EVAL="$REPO/projects/shinrai/factory/eval"

log() { printf '[ws-factory-datasets] %s\n' "$*"; }
die() { printf '[ws-factory-datasets] ERROR: %s\n' "$*" >&2; exit 1; }

[[ -d "$REPO/projects/shinrai/factory" ]] || die "repo missing: $REPO"

mkdir -p "$DEST"

log "install eval deps (pillow) if needed"
if ! python3 -c "import PIL" 2>/dev/null; then
  if command -v apt-get >/dev/null 2>&1; then
    sudo apt-get update -qq && sudo apt-get install -y -qq python3-pil >/dev/null
  else
    pip3 install --break-system-packages pillow
  fi
fi

log "synthesize handwritten-sketch corpus → $SKETCH_DIR"
cd "$REPO/projects/shinrai/factory/kernel"
uv sync -q
uv run python ../eval/sketch_synth.py "$SKETCH_DIR"

if [[ "${FACTORY_SKIP_TROCR:-0}" != "1" ]]; then
  tmp_zip="$(mktemp /tmp/factory-trocr-XXXXXX.zip)"
  log "download TrOCR engineering dimension dataset (Zenodo CC-BY-4.0) → $TROCR_DIR"
  mkdir -p "$TROCR_DIR"
  curl -fsSL "$ZENODO_URL" -o "$tmp_zip"
  unzip -qo "$tmp_zip" -d "$TROCR_DIR"
  rm -f "$tmp_zip"
  log "trocr files: $(find "$TROCR_DIR" -type f | wc -l | tr -d ' ')"
else
  log "FACTORY_SKIP_TROCR=1 — skipping Zenodo download"
fi

AI_TEST_SRC="${FACTORY_AI_TEST_SRC:-}"
if [[ -n "$AI_TEST_SRC" && -d "$AI_TEST_SRC" ]]; then
  log "build ai-test-data manifest from $AI_TEST_SRC → $AI_TEST_DIR"
  python3 "$EVAL/build_ai_test_manifest.py" "$AI_TEST_SRC" -o "$AI_TEST_DIR" --copy
elif [[ -d "$AI_TEST_DIR" && -f "$AI_TEST_DIR/manifest.json" ]]; then
  log "ai-test-data already staged ($AI_TEST_DIR)"
else
  log "ai-test-data not staged — set FACTORY_AI_TEST_SRC to Mac AIテストデータ path on sync host"
fi

cat >"$DEST/MANIFEST.md" <<EOF
# FACTORY datasets (WS archive)

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

| Path | Samples | License | Purpose |
|------|---------|---------|---------|
| \`handwritten-sketch/\` | $(jq -r '.sample_count' "$SKETCH_DIR/manifest.json" 2>/dev/null || echo '?') | Proprietary (synthetic from SHINRAI fixtures) | End-to-end SketchIR + OCR + OpenSCAD verification |
| \`ai-test-data/\` | $(jq -r '.sample_count' "$AI_TEST_DIR/manifest.json" 2>/dev/null || echo '—') | Customer (Shinrai-Factory AIテストデータ) | Real PDF tiers: easy/standard/complex → verify-only CAD pipeline |
| \`trocr-engineering/\` | 2000 OCR crops | [CC-BY-4.0](https://doi.org/10.5281/zenodo.17954161) | Engineering dimension text OCR lane (val subset in eval) |

Verify:
\`\`\`bash
bash ops/ws-factory-sketch-verify.sh
\`\`\`
EOF

log "done → $DEST"
log "  handwritten-sketch: $(find "$SKETCH_DIR" -name '*.png' | wc -l | tr -d ' ') PNGs"
log "  manifest: $SKETCH_DIR/manifest.json"
