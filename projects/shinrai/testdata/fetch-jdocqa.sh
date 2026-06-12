#!/usr/bin/env bash
# fetch-jdocqa.sh — JDocQA test annotations + page images → the WS dataset drive.
# License: CC BY-SA 4.0 annotations (verified 2026-06-12 — see LICENSES.md). Cite:
# Onami et al., "JDocQA: Japanese Document Question Answering Dataset" (LREC-COLING 2024).
#
# Provenance (verified 2026-06-12):
# - shunk031/JDocQA on HF is a LOADER SCRIPT (no data; datasets>=3 dropped script
#   support) and its source-PDF S3 URL (vlm-lab-fileshare…/pdf_files.zip) now 403s —
#   the official PDF channel is a request form on github.com/mizuumi/JDocQA.
# - Annotations live at github.com/mizuumi/JDocQA dataset/annotation_files/*.json
#   (JSONL; question_page_number = page-level ground truth; bbox RECTANGLES were
#   never published, so the TRUST eval scores clue-PAGE match, not IoU).
# - Page images: speed/JDocQA on HF (the llm-jp-eval-mm eval set, 1,164 test rows,
#   up to 4 relevant page images per QA, pdf2image conversion of the originals).
# Run ON the WS.
set -euo pipefail
DEST="${1:-/mnt/e/ai/datasets/jdocqa}"
if [[ -f "$DEST/annotations/jdocqa_test_all.json" && -f "$DEST/images/test-00001-of-00002.parquet" ]]; then
  echo "already fetched → $DEST"; exit 0
fi
mkdir -p "$DEST/annotations" "$DEST/images"

echo "annotations (mizuumi/JDocQA, test+validation)…"
curl -fL --retry 3 -o "$DEST/annotations/jdocqa_test_all.json" \
  "https://raw.githubusercontent.com/mizuumi/JDocQA/main/dataset/annotation_files/jdocqa_test_all.json"
curl -fL --retry 3 -o "$DEST/annotations/jdocqa_validation_all.json" \
  "https://github.com/mizuumi/JDocQA/raw/main/dataset/annotation_files/jdocqa_validation_all.json"
curl -fsL -o "$DEST/annotations/FIELDS.md" \
  "https://raw.githubusercontent.com/mizuumi/JDocQA/main/dataset/README.md"

echo "page images (speed/JDocQA parquet, ≈578 MB)…"
for shard in test-00000-of-00002.parquet test-00001-of-00002.parquet; do
  curl -fL --retry 3 --retry-delay 5 -o "$DEST/images/$shard" \
    "https://huggingface.co/datasets/speed/JDocQA/resolve/main/data/$shard"
done

echo "JDocQA fetched → $DEST (CC BY-SA 4.0 — cite the paper in any derivative)"
