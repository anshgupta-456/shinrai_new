#!/usr/bin/env bash
# One-shot H200 correction: OCR + Hermes + GBrain (Spark/SIL already up).
set -euo pipefail
REPO_ROOT="${REPO_ROOT:-$HOME/ansh/shinrai/shinrai_new}"
cd "$REPO_ROOT"
export SHINRAI_SPARK_TOKEN="${SHINRAI_SPARK_TOKEN:?set SHINRAI_SPARK_TOKEN in the environment}"
export GPU_ID="${GPU_ID:-1}"

echo "======== OCR :9010 ========"
if curl -sf --max-time 3 http://127.0.0.1:9010/health | grep -q 'model_loaded.: *true'; then
  echo "[skip] OCR healthy"
else
  bash ops/h200-unlimited-ocr-bringup.sh
fi

echo "======== Hermes + GBrain ========"
bash ops/h200-hermes-gbrain-bringup.sh

echo "======== port audit ========"
bash ops/h200-server-port-audit.sh
echo DONE
