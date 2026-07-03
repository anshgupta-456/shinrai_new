#!/usr/bin/env bash
# ws-factory-genie-setup.sh — AgiBot Genie Sim platform + C-lane VLM weights.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Genie Sim (https://github.com/AgibotTech/genie_sim) = embodied-AI sim +
# spatial benchmark (VLM auto-eval, 200+ tasks). It is NOT a single HF sketch
# model — the Factory C-lane serves InternVL2.5-8B (GO-1 VLM family) for A/B/C
# against Gemma 26B (A) and ERNIE 4.5 VL Thinking (B).
#
# Usage:
#   bash ops/ws-factory-genie-setup.sh clone      # genie_sim repo (eval reference)
#   bash ops/ws-factory-genie-setup.sh download   # InternVL2.5-8B weights
#   bash ops/ws-factory-genie-setup.sh all
#   bash ops/ws-factory-genie-setup.sh status
set -euo pipefail

GENIE_SIM_DIR="${SHINRAI_GENIE_SIM_ROOT:-/mnt/e/models/genie_sim/genie_sim}"
MODELS_ROOT="${SHINRAI_GENIE_MODELS:-/mnt/e/models/genie}"
HF_VLM="OpenGVLab/InternVL2_5-8B-Instruct"
VLM_DIR="${MODELS_ROOT}/InternVL2_5-8B-Instruct"

log() { printf '[genie-setup] %s\n' "$*"; }

ensure_hf() {
  if command -v huggingface-cli >/dev/null 2>&1; then return; fi
  if command -v uv >/dev/null 2>&1; then
    uv pip install --system huggingface_hub 2>/dev/null || uv tool install huggingface_hub
    export PATH="${HOME}/.local/bin:${PATH}"
  else
    pip3 install --user huggingface_hub
    export PATH="${HOME}/.local/bin:${PATH}"
  fi
}

clone_genie_sim() {
  mkdir -p "$(dirname "$GENIE_SIM_DIR")"
  if [[ -d "$GENIE_SIM_DIR/.git" ]]; then
    log "genie_sim exists — pulling"
    git -C "$GENIE_SIM_DIR" pull --ff-only || true
  else
    log "Cloning AgibotTech/genie_sim …"
    git clone --depth 1 https://github.com/AgibotTech/genie_sim.git "$GENIE_SIM_DIR"
  fi
}

download_vlm() {
  ensure_hf
  mkdir -p "$VLM_DIR"
  log "Downloading ${HF_VLM} → ${VLM_DIR} …"
  huggingface-cli download "$HF_VLM" --local-dir "$VLM_DIR" --local-dir-use-symlinks False
}

status() {
  echo "=== Genie Sim / C-lane VLM ==="
  echo "Platform: ${GENIE_SIM_DIR} $([[ -d ${GENIE_SIM_DIR}/.git ]] && echo '(cloned)' || echo '(missing)')"
  echo "C-lane VLM: ${VLM_DIR} $([[ -d ${VLM_DIR} ]] && du -sh ${VLM_DIR} 2>/dev/null | cut -f1 || echo '(missing)')"
  echo ""
  echo "Serve:  bash ops/ws-gpu-genie-window.sh start   # :8008, genius OFF"
  echo "Eval:   FACTORY_VISION_BACKEND=genie  or  run_ai_test_eval.py --abc"
}

case "${1:-status}" in
  clone) clone_genie_sim; status ;;
  download) download_vlm; status ;;
  all) clone_genie_sim; download_vlm; status ;;
  status) status ;;
  *)
    echo "Usage: $0 {clone|download|all|status}"
    exit 2
    ;;
esac
