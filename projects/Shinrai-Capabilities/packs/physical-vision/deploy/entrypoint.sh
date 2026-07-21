#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 DO_NOT_TRACK=1

case "${SHINRAI_PROCESS:-api}" in
  api) exec uvicorn shinrai_physical_vision.app:app --host 127.0.0.1 --port 8080 --no-access-log ;;
  mcp) exec python3 /opt/shinrai/mcp/server.py ;;
  evaluate) exec /opt/shinrai/deploy/evaluate.sh "$@" ;;
  *) echo "undeclared process" >&2; exit 64 ;;
esac
