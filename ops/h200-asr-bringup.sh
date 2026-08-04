#!/usr/bin/env bash
# Bring up ASR sidecar :8211 on H200 (CPU). Requires staged models under SHINRAI_ASR_MODELS.
# Usage: bash ops/h200-asr-bringup.sh
set -euo pipefail

ROOT="${SHINRAI_WS_ROOT:-$HOME/ansh/shinrai/shinrai_new}"
ASR="$ROOT/projects/shinrai/asr"
PORT="${SHINRAI_ASR_PORT:-8211}"
MODELS="${SHINRAI_ASR_MODELS:-$HOME/ansh/models/asr}"
UV="${UV:-$HOME/.local/bin/uv}"

cd "$ASR"
if [[ ! -x "$UV" ]]; then
  echo "ERROR: uv missing" >&2
  exit 1
fi

need_ja="$MODELS/kotoba-whisper-v2.0-faster"
need_en="$MODELS/faster-whisper-large-v3-turbo-ct2"
if [[ ! -d "$need_ja" || ! -d "$need_en" ]]; then
  echo "ERROR: ASR models not staged under $MODELS" >&2
  echo "  need: $need_ja" >&2
  echo "  need: $need_en" >&2
  echo "Stage from WS /mnt/d/models/asr or download CT2 snapshots, then re-run." >&2
  exit 2
fi

echo "== asr venv =="
if [[ ! -d .venv ]]; then
  "$UV" venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
"$UV" sync

export SHINRAI_ASR_MODELS="$MODELS"
export SHINRAI_ASR_DEVICE="${SHINRAI_ASR_DEVICE:-cpu}"
export SHINRAI_ASR_COMPUTE="${SHINRAI_ASR_COMPUTE:-int8}"
export HF_HUB_OFFLINE=1

pkill -f "uvicorn shinrai_asr.server:app --host 127.0.0.1 --port ${PORT}" 2>/dev/null || true
sleep 1

echo "== start ASR on :${PORT} =="
nohup python -m uvicorn shinrai_asr.server:app --host 127.0.0.1 --port "$PORT" \
  >/tmp/asr-${PORT}.log 2>&1 &
echo "pid=$!"
for i in $(seq 1 90); do
  if curl -sf "http://127.0.0.1:${PORT}/health" >/dev/null; then
    curl -sS "http://127.0.0.1:${PORT}/health"; echo
    exit 0
  fi
  sleep 2
done
echo "ERROR: ASR not healthy — /tmp/asr-${PORT}.log" >&2
tail -40 "/tmp/asr-${PORT}.log" >&2 || true
exit 1
