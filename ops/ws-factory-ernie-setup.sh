#!/usr/bin/env bash
# ws-factory-ernie-setup.sh — download Baidu ERNIE 4.5 weights for Factory eval lane.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Models (Apache-2.0, on-prem only):
#   baidu/ERNIE-4.5-21B-A3B-PT          — text MoE (21B total / 3B active)
#   baidu/ERNIE-4.5-VL-28B-A3B-Thinking — VLM + thinking (Factory sketch eval)
#
# WS GPU LAW: ERNIE VL needs the genius stopped. On 48GB Ada use FastDeploy wint8
# (see ops/ws-gpu-ernie-window.sh). vLLM BF16 needs ~80GB — not our default path.
#
# Usage:
#   bash ops/ws-factory-ernie-setup.sh download   # HF snapshot both models
#   bash ops/ws-factory-ernie-setup.sh vl-only    # VL thinking only
#   bash ops/ws-factory-ernie-setup.sh text-only  # 21B text only
#   bash ops/ws-factory-ernie-setup.sh status
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
# shellcheck source=/dev/null
source "$REPO/ops/ws-hf-auth.sh" 2>/dev/null || true

MODELS_ROOT="${SHINRAI_ERNIE_MODELS:-/mnt/e/models/ernie45}"
HF_VL="baidu/ERNIE-4.5-VL-28B-A3B-Thinking"
HF_TEXT="baidu/ERNIE-4.5-21B-A3B-PT"
VL_DIR="${MODELS_ROOT}/ERNIE-4.5-VL-28B-A3B-Thinking"
TEXT_DIR="${MODELS_ROOT}/ERNIE-4.5-21B-A3B-PT"

log() { printf '[ernie-setup] %s\n' "$*"; }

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

download_vl() {
  ensure_hf
  mkdir -p "$VL_DIR"
  log "Downloading ${HF_VL} → ${VL_DIR} …"
  if command -v hf >/dev/null 2>&1; then
    hf download "$HF_VL" --local-dir "$VL_DIR"
  else
    huggingface-cli download "$HF_VL" --local-dir "$VL_DIR" --local-dir-use-symlinks False
  fi
}

download_text() {
  ensure_hf
  mkdir -p "$TEXT_DIR"
  log "Downloading ${HF_TEXT} → ${TEXT_DIR} …"
  if command -v hf >/dev/null 2>&1; then
    hf download "$HF_TEXT" --local-dir "$TEXT_DIR"
  else
    huggingface-cli download "$HF_TEXT" --local-dir "$TEXT_DIR" --local-dir-use-symlinks False
  fi
}

status() {
  echo "=== ERNIE 4.5 model cache ==="
  echo "Root: ${MODELS_ROOT}"
  for d in "$VL_DIR" "$TEXT_DIR"; do
    if [[ -d "$d" ]]; then
      local n
      n=$(find "$d" -type f 2>/dev/null | wc -l | tr -d ' ')
      echo "  $(basename "$d"): ${n} files ($(du -sh "$d" 2>/dev/null | cut -f1))"
    else
      echo "  $(basename "$d"): missing"
    fi
  done
  echo ""
  echo "Serve VL (48GB): bash ops/ws-gpu-ernie-window.sh start"
  echo "Factory env:     FACTORY_VISION_BACKEND=ernie FACTORY_ERNIE_VL_URL=http://host.docker.internal:8007/v1"
}

case "${1:-status}" in
  download) download_vl; download_text; status ;;
  vl-only) download_vl; status ;;
  text-only) download_text; status ;;
  status) status ;;
  *)
    echo "Usage: $0 {download|vl-only|text-only|status}"
    exit 2
    ;;
esac
