#!/usr/bin/env bash
# ws-factory-mesh-setup.sh — download open-source image→mesh backends for Factory eval.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# IMPORTANT — Seed3D correction:
#   github.com/Seed3D/Seed3D is NOT open weights. It is a demo README for Seed3D 1.0.
#   Seed3D 2.0 is Volcengine API-only (doubao-seed3d-2-0-260328). No self-host.
#
# What we actually install (real open source):
#   microsoft/TRELLIS.2-4B  — MIT, HF weights, ~24GB VRAM inference
#   tencent/Hunyuan3D-2.1   — community license, optional second backend
#
# WS GPU LAW: TRELLIS needs ~24GB VRAM. Stop the 26B genius before smoke test:
#   bash ops/ws-llm-switch.sh status   # check what's running
#   docker stop llm-genius llm-qwopus  # eval window only — restore with `product` after
#
# Usage:
#   bash ops/ws-factory-mesh-setup.sh trellis          # clone + HF download
#   bash ops/ws-factory-mesh-setup.sh trellis-smoke    # run one fixture (needs GPU headroom)
#   bash ops/ws-factory-mesh-setup.sh status
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
# shellcheck source=/dev/null
source "$REPO/ops/ws-hf-auth.sh" 2>/dev/null || true

MODELS_ROOT="${SHINRAI_MESH_MODELS:-/mnt/e/models}"
TRELLIS_DIR="${MODELS_ROOT}/trellis2/TRELLIS.2"
HF_MODEL="microsoft/TRELLIS.2-4B"
FIXTURE="${SHINRAI_MESH_FIXTURE:-/tmp/v4_1.png}"

log() { printf '[mesh-setup] %s\n' "$*"; }

cmd="${1:-status}"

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

clone_trellis() {
  mkdir -p "$(dirname "$TRELLIS_DIR")"
  if [[ -d "$TRELLIS_DIR/.git" ]]; then
    log "TRELLIS.2 repo exists — pulling"
    git -C "$TRELLIS_DIR" pull --ff-only || true
  else
    rm -rf "$TRELLIS_DIR"
    log "Cloning microsoft/TRELLIS.2 (recursive)…"
    git clone -b main https://github.com/microsoft/TRELLIS.2.git "$TRELLIS_DIR" --recursive
  fi
  mkdir -p "$TRELLIS_DIR/scripts"
  cat >"$TRELLIS_DIR/scripts/factory_mesh_smoke.py" <<'PY'
"""Minimal Factory smoke wrapper around TRELLIS.2 image→GLB."""
import argparse
from pathlib import Path

def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--image", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--model", default="microsoft/TRELLIS.2-4B")
    args = p.parse_args()
    from PIL import Image
    from trellis2.pipelines import Trellis2ImageTo3DPipeline

    pipeline = Trellis2ImageTo3DPipeline.from_pretrained(args.model)
    pipeline.cuda()
    image = Image.open(args.image)
    mesh = pipeline.run(image)[0]
    mesh.simplify(16777216)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(str(out))
    print(f"wrote {out}")

if __name__ == "__main__":
    main()
PY
}

download_trellis_weights() {
  ensure_hf
  local cache="${MODELS_ROOT}/hf-cache"
  mkdir -p "$cache"
  export HF_HOME="$cache"
  export PATH="${HOME}/.local/bin:${PATH}"
  local hfcli
  hfcli=$(command -v huggingface-cli || command -v hf || true)
  if [[ -z "$hfcli" ]]; then
    log "huggingface-cli not found — install huggingface_hub then re-run"
    exit 1
  fi
  log "Downloading ${HF_MODEL} to ${cache}/…"
  hf download "$HF_MODEL" --local-dir "${MODELS_ROOT}/trellis2/${HF_MODEL##*/}"
  log "Weights downloaded to ${MODELS_ROOT}/trellis2/${HF_MODEL##*/}"
}

trellis_smoke() {
  [[ -d "$TRELLIS_DIR" ]] || { log "Run: $0 trellis first"; exit 1; }
  used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1)
  if [[ "${used:-0}" -gt 30000 ]]; then
    log "GPU ${used} MiB in use — stop llm-genius first (needs ~24GB free for TRELLIS)"
    exit 1
  fi
  img="$FIXTURE"
  if [[ ! -f "$img" ]]; then
    log "No fixture at $img — set SHINRAI_MESH_FIXTURE to a PNG"
    exit 1
  fi
  cd "$TRELLIS_DIR"
  # Install deps if missing (best-effort; full install per upstream README)
  pip install -q torch torchvision pillow 2>/dev/null || true
  python3 scripts/factory_mesh_smoke.py --image "$img" --out /tmp/factory_mesh_smoke.glb
  log "Smoke OK → /tmp/factory_mesh_smoke.glb"
}

status() {
  echo "=== Mesh preview backends ==="
  echo "TRELLIS repo:  ${TRELLIS_DIR} ($([[ -d ${TRELLIS_DIR}/.git ]] && echo present || echo missing))"
  echo "HF model:      ${HF_MODEL}"
  echo "Hunyuan repo:  ${MODELS_ROOT}/hunyuan3d/Hunyuan3D-2.1"
  echo "Seed3D:        NOT self-hostable (API-only)"
  nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader 2>/dev/null || true
}

case "$cmd" in
  trellis) clone_trellis && download_trellis_weights && status ;;
  trellis-smoke) trellis_smoke ;;
  status) status ;;
  *)
    echo "Usage: $0 {trellis|trellis-smoke|status}"
    exit 2
    ;;
esac
