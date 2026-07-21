#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1
export HF_HUB_DISABLE_TELEMETRY=1 DO_NOT_TRACK=1 TOKENIZERS_PARALLELISM=false

case "${SHINRAI_PROCESS:-evaluate}" in
  evaluate) exec /opt/shinrai/deploy/evaluate.sh "$@" ;;
  *) echo "undeclared evaluation process" >&2; exit 64 ;;
esac
