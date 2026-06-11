#!/usr/bin/env bash
# fetch-ndl-ocr.sh — NDL pdmocrdataset-part1 subset → the WS dataset drive.
# License: Public Domain Mark (verified 2026-06-12 — see LICENSES.md).
# Run ON the WS. Shallow clone on ext4 (drvfs can't host .git), bounded copy.
set -euo pipefail
DEST="${1:-/mnt/e/ai/datasets/ndl-ocr-part1}"
N="${2:-80}"   # images+annotations to keep (eval subset; full set is large)
[[ -d "$DEST" && -n "$(ls -A "$DEST" 2>/dev/null)" ]] && { echo "already fetched → $DEST"; exit 0; }
SCRATCH=$(mktemp -d ~/ndl-fetch-XXXX)
git clone --depth 1 https://github.com/ndl-lab/pdmocrdataset-part1 "$SCRATCH/repo"
mkdir -p "$DEST"
cp "$SCRATCH/repo/README.md" "$DEST/" 2>/dev/null || true
cp "$SCRATCH/repo/info.csv" "$DEST/" 2>/dev/null || true
# take a deterministic subset (sorted) of paired image+annotation files
find "$SCRATCH/repo" -type f \( -name '*.jpg' -o -name '*.json' \) | sort | head -n "$N" | while read -r f; do
  rel="${f#"$SCRATCH"/repo/}"
  mkdir -p "$DEST/$(dirname "$rel")"
  cp "$f" "$DEST/$rel"
done
rm -rf "$SCRATCH"
echo "fetched $(find "$DEST" -type f | wc -l) files → $DEST (PDM; keep the notation)"
