#!/usr/bin/env bash
# ws-asr-stage.sh — stage the diarization model for the ASR sidecar (P9·1).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Run ON the WS (WSL user dev). Whisper models are already cached at
# /mnt/d/models/asr (P2). This stages pyannote community-1 (CC-BY-4.0 —
# attribution lives in projects/shinrai/asr/THIRD-PARTY-LICENSES.md) so the
# sidecar can diarize fully OFFLINE (HF_HUB_OFFLINE=1 at runtime).
set -euo pipefail

ASR_DIR="${SHINRAI_ASR_MODELS_HOST:-/mnt/d/models/asr}"
TARGET="$ASR_DIR/pyannote-community-1"

log() { printf '[asr-stage] %s\n' "$*"; }

log "whisper models present:"
ls "$ASR_DIR" | sed 's/^/  /'

if [[ -d "$TARGET" && -f "$TARGET/config.yaml" ]]; then
  log "pyannote community-1 already staged → $TARGET"
  exit 0
fi

command -v git-lfs >/dev/null || { sudo apt-get update -qq && sudo apt-get install -y -qq git-lfs; git lfs install; }
log "cloning pyannote/speaker-diarization-community-1 (CC-BY-4.0)…"
GIT_LFS_SKIP_SMUDGE=0 git clone --depth 1 \
  https://huggingface.co/pyannote/speaker-diarization-community-1 "$TARGET"
ls -la "$TARGET" | head -10
log "staged. Sidecar will report diarization=ready after restart."
