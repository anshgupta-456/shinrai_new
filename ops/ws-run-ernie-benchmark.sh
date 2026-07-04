#!/usr/bin/env bash
# Run ERNIE B-lane VLM benchmark (68 PDFs). Requires FastDeploy ERNIE on :8007.
set -euo pipefail
REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
BENCH_DIR="${FACTORY_VLM_BENCH_DIR:-/mnt/e/ai/datasets/factory/vlm-benchmark-20260703}"
LOG="${HOME}/.shinrai/vlm-benchmark-ernie.log"
PY="${REPO}/projects/shinrai/factory/kernel/.venv/bin/python"
EVAL="${REPO}/projects/shinrai/factory/eval/run_ai_test_eval.py"

mkdir -p "$(dirname "$LOG")" "${BENCH_DIR}/ernie"
exec "$PY" "$EVAL" \
  --dataset /mnt/e/ai/datasets/factory/ai-test-data \
  --gate hybrid \
  --vision-backend ernie \
  --genius-url http://127.0.0.1:8007/v1 \
  --ingest-url http://127.0.0.1:8209 \
  --work-dir "${BENCH_DIR}/ernie" \
  --tier easy,standard,complex \
  --max-redo 0 \
  2>&1 | tee "$LOG"
