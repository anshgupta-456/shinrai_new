#!/usr/bin/env bash
# Download latest Gemma 4 12B Q4 (QAT Dynamic UD-Q4_K_XL) + mmproj for Factory vision.
# Run ON the H200: bash ops/h200-download-gemma12b-qat-q4.sh
#
# Target (cold sidecar :8005):
#   ~/ansh/models/gemma-4-12B-it/gemma-4-12B-it-qat-UD-Q4_K_XL.gguf
#   ~/ansh/models/gemma-4-12B-it/mmproj-F16.gguf
#
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
set -euo pipefail

DEST="${GEMMA12B_DIR:-$HOME/ansh/models/gemma-4-12B-it}"
REPO="${GEMMA12B_HF_REPO:-unsloth/gemma-4-12B-it-qat-GGUF}"
WEIGHT="${GEMMA12B_HF_WEIGHT:-gemma-4-12B-it-qat-UD-Q4_K_XL.gguf}"
MMPROJ="${GEMMA12B_HF_MMPROJ:-mmproj-F16.gguf}"

mkdir -p "$DEST"
cd "$DEST"

need_weight=0
need_mmproj=0
[[ -f "$DEST/$WEIGHT" ]] || need_weight=1
[[ -f "$DEST/$MMPROJ" ]] || need_mmproj=1
if [[ "$need_weight" -eq 0 && "$need_mmproj" -eq 0 ]]; then
  echo "[h200-gemma12b-dl] already present:"
  ls -lah "$DEST/$WEIGHT" "$DEST/$MMPROJ"
  exit 0
fi

download_one() {
  local file="$1"
  if command -v hf >/dev/null 2>&1; then
    hf download "$REPO" "$file" --local-dir "$DEST"
  elif command -v huggingface-cli >/dev/null 2>&1; then
    huggingface-cli download "$REPO" "$file" --local-dir "$DEST"
  else
    echo "[h200-gemma12b-dl] hf CLI missing — curl resolve (resume-friendly)"
    curl -L --fail --retry 8 -C - -o "$DEST/$file" \
      "https://huggingface.co/$REPO/resolve/main/$file"
  fi
}

[[ "$need_weight" -eq 1 ]] && download_one "$WEIGHT"
[[ "$need_mmproj" -eq 1 ]] && download_one "$MMPROJ"

ls -lah "$DEST/$WEIGHT" "$DEST/$MMPROJ"
echo "[h200-gemma12b-dl] OK — start with: bash ops/h200-start-gemma12b-8005.sh"
