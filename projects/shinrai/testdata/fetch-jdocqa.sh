#!/usr/bin/env bash
# fetch-jdocqa.sh — JDocQA annotations (+ optional doc subset) → the WS dataset drive.
# License: CC BY-SA 4.0 annotations (verified 2026-06-12 — see LICENSES.md). Cite:
# Onami et al., "JDocQA: Japanese Document Question Answering Dataset" (LREC-COLING 2024).
# Run ON the WS. Uses the project uv env for huggingface_hub.
set -euo pipefail
DEST="${1:-/mnt/e/ai/datasets/jdocqa}"
[[ -d "$DEST" && -n "$(ls -A "$DEST" 2>/dev/null)" ]] && { echo "already fetched → $DEST"; exit 0; }
mkdir -p "$DEST"
python3 - "$DEST" <<'PY'
import sys
from huggingface_hub import snapshot_download

dest = sys.argv[1]
# annotations + loader only (the 5.5k source PDFs download lazily at eval time)
snapshot_download(
    repo_id="shunk031/JDocQA",
    repo_type="dataset",
    local_dir=dest,
)
print("snapshot →", dest)
PY
echo "JDocQA annotations fetched (CC BY-SA 4.0 — cite the paper in any derivative)"
