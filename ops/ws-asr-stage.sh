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

# THE REPO IS HF-GATED (confirmed 2026-06-12 — anonymous clone hangs on a
# credential prompt; that silent hang hid this since P9·1). FOUNDER ITEM:
#   1. huggingface.co account → accept the model conditions on
#      hf.co/pyannote/speaker-diarization-community-1
#   2. put a read token in ~/.shinrai/hf.token on the WS (never in git)
HF_TOKEN_FILE="$HOME/.shinrai/hf.token"
[[ -s "$HF_TOKEN_FILE" ]] || { log "ERROR: gated repo — founder must place an HF read token at $HF_TOKEN_FILE (see comments)"; exit 2; }
chmod 600 "$HF_TOKEN_FILE" 2>/dev/null || true
[[ "$(stat -c %a "$HF_TOKEN_FILE")" == "600" ]] || { log "ERROR: $HF_TOKEN_FILE must be mode 600"; exit 2; }
HF_TOKEN="$(cat "$HF_TOKEN_FILE")"

# Token NEVER rides argv (ps-visible) or the remote URL (persists in the
# scratch .git/config): auth goes via http.extraHeader in a 0600 git config
# consumed through GIT_CONFIG_GLOBAL. git-lfs honors the same header.
GITCFG="$(mktemp)"
chmod 600 "$GITCFG"
git config --file "$GITCFG" "http.https://huggingface.co/.extraHeader" "Authorization: Bearer ${HF_TOKEN}"
trap 'rm -f "$GITCFG"' EXIT

# drvfs cannot host .git (chmod fails) — clone on ext4, copy the payload only.
SCRATCH="$(mktemp -d ~/asr-stage-XXXX)"
log "cloning pyannote/speaker-diarization-community-1 (CC-BY-4.0, gated) → ext4 scratch…"
GIT_CONFIG_GLOBAL="$GITCFG" GIT_TERMINAL_PROMPT=0 GIT_LFS_SKIP_SMUDGE=0 git clone --depth 1 \
  https://huggingface.co/pyannote/speaker-diarization-community-1 "$SCRATCH/repo"
mkdir -p "$TARGET"
rsync -a --exclude=.git "$SCRATCH/repo/" "$TARGET/"
rm -rf "$SCRATCH"
ls -la "$TARGET" | head -10
log "staged. Sidecar will report diarization=ready after restart."
