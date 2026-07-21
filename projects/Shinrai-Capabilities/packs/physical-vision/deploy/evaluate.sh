#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

if [[ "$#" -ne 4 || "$1" != "--manifest" || "$2" != "/evaluation/cases.json" || "$3" != "--output" || "$4" != "/results/report.json" ]]; then
  echo "fixed evaluation arguments are required" >&2
  exit 64
fi

export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 DO_NOT_TRACK=1
export SHINRAI_EVAL_SOURCE_ROOT=/evaluation/sources
export SHINRAI_PHYSICAL_VISION_MODEL_PATH=/models/nvidia/Cosmos3-Edge/6f58f6b4c91288838e60b6bcb2cc45d997e961de
exec python3 /opt/shinrai/eval/harness.py "$@"
