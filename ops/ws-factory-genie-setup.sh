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

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
# shellcheck source=/dev/null
source "$REPO/ops/ws-hf-auth.sh" 2>/dev/null || true

GENIE_SIM_DIR="${SHINRAI_GENIE_SIM_ROOT:-/mnt/e/models/genie_sim/genie_sim}"
MODELS_ROOT="${SHINRAI_GENIE_MODELS:-/mnt/e/models/genie}"
HF_VLM="OpenGVLab/InternVL2_5-8B"
HF_VLM_AWQ="OpenGVLab/InternVL2_5-8B-AWQ"
VLM_DIR="${MODELS_ROOT}/InternVL2_5-8B-Instruct"
VLM_AWQ_DIR="${MODELS_ROOT}/InternVL2_5-8B-AWQ"

log() { printf '[genie-setup] %s\n' "$*"; }

ensure_hf() {
  # shellcheck source=/dev/null
  source "$REPO/ops/ws-hf-auth.sh" 2>/dev/null || true
  if [[ -z "${HF_TOKEN:-}" && -f "${HOME}/.shinrai/hf.token" ]]; then
    HF_TOKEN="$(python3 -c "print(open('${HOME}/.shinrai/hf.token', encoding='utf-8').read().strip())")"
    export HF_TOKEN HUGGING_FACE_HUB_TOKEN="$HF_TOKEN"
  fi
  if command -v hf >/dev/null 2>&1; then return; fi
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

download_vlm_awq() {
  ensure_hf
  mkdir -p "$VLM_AWQ_DIR"
  log "Downloading ${HF_VLM_AWQ} → ${VLM_AWQ_DIR} (co-resident beside genius) …"
  if command -v hf >/dev/null 2>&1; then
    hf download "$HF_VLM_AWQ" --local-dir "$VLM_AWQ_DIR"
  else
    huggingface-cli download "$HF_VLM_AWQ" --local-dir "$VLM_AWQ_DIR" --local-dir-use-symlinks False
  fi
}

download_vlm() {
  ensure_hf
  mkdir -p "$VLM_DIR"
  log "Downloading ${HF_VLM} → ${VLM_DIR} …"
  if command -v hf >/dev/null 2>&1; then
    hf download "$HF_VLM" --local-dir "$VLM_DIR"
  else
    huggingface-cli download "$HF_VLM" --local-dir "$VLM_DIR" --local-dir-use-symlinks False
  fi
}

status() {
  echo "=== Genie Sim / C-lane VLM ==="
  echo "Platform: ${GENIE_SIM_DIR} $([[ -d ${GENIE_SIM_DIR}/.git ]] && echo '(cloned)' || echo '(missing)')"
  echo "C-lane VLM (FP16): ${VLM_DIR} $([[ -d ${VLM_DIR} ]] && du -sh ${VLM_DIR} 2>/dev/null | cut -f1 || echo '(missing)')"
  echo "C-lane VLM (AWQ):  ${VLM_AWQ_DIR} $([[ -d ${VLM_AWQ_DIR} ]] && du -sh ${VLM_AWQ_DIR} 2>/dev/null | cut -f1 || echo '(missing)')"
  echo ""
  echo "Serve eval:       bash ops/ws-gpu-genie-window.sh start"
  echo "Serve hybrid:     bash ops/ws-gpu-genie-window.sh coresident   # AWQ beside genius"
  echo "Eval:   FACTORY_VISION_BACKEND=genie  or  run_ai_test_eval.py --abc"
}

case "${1:-status}" in
  clone) clone_genie_sim; status ;;
  download) download_vlm; status ;;
  download-awq) download_vlm_awq; status ;;
  all) clone_genie_sim; download_vlm; download_vlm_awq; status ;;
  status) status ;;
  *)
    echo "Usage: $0 {clone|download|all|status}"
    exit 2
    ;;
esac
