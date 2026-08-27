#!/usr/bin/env bash
# Download Gemma 4 26B-A4B mmproj (vision tower) for the product genius.
# Run ON the H200: bash ops/h200-download-gemma26b-mmproj.sh
#
# The live genius GGUF is text-only until --mmproj is staged. Without it,
# llama-server returns: "image input is not supported … provide the mmproj"
# and Education handwritten grading (E-004) cannot see page pixels.
#
# Target:
#   ~/ansh/models/gemma-4-26B-A4B-it/mmproj-F16.gguf
#   (main weights already at …/gemma-4-26B-A4B-it-Q4_0.gguf)
#
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
set -euo pipefail

DEST="${GEMMA26B_DIR:-$HOME/ansh/models/gemma-4-26B-A4B-it}"
REPO="${GEMMA26B_HF_REPO:-unsloth/gemma-4-26B-A4B-it-GGUF}"
MMPROJ="${GEMMA26B_HF_MMPROJ:-mmproj-F16.gguf}"
# F16 ≈ 1.19 GiB; refuse a truncated download.
MIN_BYTES="${GEMMA26B_MMPROJ_MIN_BYTES:-1000000000}"

mkdir -p "$DEST"
cd "$DEST"

if [[ -f "$DEST/$MMPROJ" ]]; then
  sz=$(stat -c%s "$DEST/$MMPROJ")
  if [[ "$sz" -ge "$MIN_BYTES" ]]; then
    echo "[h200-gemma26b-mmproj] already present:"
    ls -lah "$DEST/$MMPROJ"
    exit 0
  fi
  echo "[h200-gemma26b-mmproj] truncated ($sz < $MIN_BYTES) — re-downloading"
  rm -f "$DEST/$MMPROJ"
fi

download_one() {
  local file="$1"
  if command -v hf >/dev/null 2>&1; then
    hf download "$REPO" "$file" --local-dir "$DEST"
  elif command -v huggingface-cli >/dev/null 2>&1; then
    huggingface-cli download "$REPO" "$file" --local-dir "$DEST"
  else
    echo "[h200-gemma26b-mmproj] hf CLI missing — curl resolve (resume-friendly)"
    curl -L --fail --retry 8 -C - -o "$DEST/$file" \
      "https://huggingface.co/$REPO/resolve/main/$file"
  fi
}

download_one "$MMPROJ"
sz=$(stat -c%s "$DEST/$MMPROJ")
[[ "$sz" -ge "$MIN_BYTES" ]] || {
  echo "ERROR: download too small ($sz)" >&2
  exit 1
}
ls -lah "$DEST/$MMPROJ"
echo "[h200-gemma26b-mmproj] OK — stage with: bash ops/h200-stage-gemma26b-mmproj.sh"
