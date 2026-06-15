#!/usr/bin/env bash
# ws-asr-stage.sh — stage the diarization models for the ASR sidecar.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Run ON the WS (WSL user dev). Whisper models are already cached at
# /mnt/d/models/asr (P2). This stages the sherpa-onnx diarization pair so the
# sidecar can diarize fully OFFLINE on CPU:
#   • segmentation: pyannote-segmentation-3.0 ONNX  (MIT)
#   • embedding:    3D-Speaker ERes2Net ONNX        (Apache-2.0)
# Both are NON-GATED plain GitHub-release assets — NO HuggingFace token, no
# "accept terms", no torch/CUDA. (Replaces the HF-gated pyannote.audio
# community-1 pipeline, which could never deploy on-prem without a founder token.)
# Attribution: projects/shinrai/asr/THIRD-PARTY-LICENSES.md.
set -euo pipefail

ASR_DIR="${SHINRAI_ASR_MODELS_HOST:-/mnt/d/models/asr}"
TARGET="$ASR_DIR/sherpa-diarization"
SEG_URL="https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2"
EMB_URL="https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx"

log() { printf '[asr-stage] %s\n' "$*"; }

log "whisper models present:"
ls "$ASR_DIR" 2>/dev/null | sed 's/^/  /'

if [[ -f "$TARGET/segmentation.onnx" && -f "$TARGET/embedding.onnx" ]]; then
  log "sherpa-onnx diarization already staged → $TARGET"
  exit 0
fi

mkdir -p "$TARGET"
SCRATCH="$(mktemp -d ~/asr-stage-XXXX)"
trap 'rm -rf "$SCRATCH"' EXIT

# 1) segmentation (MIT) — tarball → extract model.onnx
log "downloading pyannote-segmentation-3.0 ONNX (MIT, non-gated)…"
curl -fL --retry 3 -o "$SCRATCH/seg.tar.bz2" "$SEG_URL"
tar -xjf "$SCRATCH/seg.tar.bz2" -C "$SCRATCH"
SEG_ONNX="$(find "$SCRATCH" -name 'model.onnx' -path '*segmentation*' | head -1)"
[[ -f "$SEG_ONNX" ]] || { log "ERROR: segmentation model.onnx not found in tarball"; exit 2; }
cp "$SEG_ONNX" "$TARGET/segmentation.onnx"

# 2) embedding (3D-Speaker ERes2Net, Apache-2.0) — single onnx
log "downloading 3D-Speaker ERes2Net embedding ONNX (Apache-2.0, non-gated)…"
curl -fL --retry 3 -o "$TARGET/embedding.onnx" "$EMB_URL"

ls -la "$TARGET" | sed 's/^/  /'
log "staged (segmentation.onnx + embedding.onnx). Rebuild + restart shinrai-asr → diarization=ready."
