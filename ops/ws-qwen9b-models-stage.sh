#!/usr/bin/env bash
# ws-qwen9b-models-stage.sh — stage Qwen3.5-9B GGUF + mmproj for llama.cpp vision.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Official multimodal weights (unsloth dynamic quant + F16 mmproj). Run ON the WS as dev.
# Idempotent — skips when the main GGUF + mmproj already exist.
set -euo pipefail

MODEL_DIR="${SHINRAI_QWEN9B_MODEL_DIR:-/mnt/d/models/qwen35-9b}"
REPO="${SHINRAI_QWEN9B_HF_REPO:-unsloth/Qwen3.5-9B-GGUF}"
MAIN_GLOB="${SHINRAI_QWEN9B_MAIN_GLOB:-*Q4_K_M*.gguf}"
MMPROJ_GLOB="${SHINRAI_QWEN9B_MMPROJ_GLOB:-*mmproj*.gguf}"

log() { printf '[qwen9b-models] %s\n' "$*"; }
die() { printf '[qwen9b-models] ERROR: %s\n' "$*" >&2; exit 1; }

mkdir -p "$MODEL_DIR"

have_main() {
  compgen -G "$MODEL_DIR"/$MAIN_GLOB >/dev/null 2>&1
}
have_mmproj() {
  compgen -G "$MODEL_DIR"/$MMPROJ_GLOB >/dev/null 2>&1
}

if have_main && have_mmproj; then
  log "already staged under $MODEL_DIR"
  ls -lh "$MODEL_DIR"/*.gguf 2>/dev/null | sed 's/^/  /' || true
  exit 0
fi

if ! python3 -c 'import huggingface_hub' 2>/dev/null; then
  log "bootstrapping huggingface_hub…"
  VENV="$(mktemp -d /tmp/qwen9b-hf-XXXX)"
  python3 -m venv "$VENV"
  "$VENV/bin/pip" install -q 'huggingface_hub>=0.26' hf_transfer
  export PATH="$VENV/bin:$PATH"
fi

export HF_HUB_ENABLE_HF_TRANSFER="${HF_HUB_ENABLE_HF_TRANSFER:-1}"
export MODEL_DIR REPO MAIN_GLOB MMPROJ_GLOB

python3 - <<'PY'
import glob
import os
from huggingface_hub import hf_hub_download, list_repo_files

model_dir = os.environ["MODEL_DIR"]
repo = os.environ["REPO"]
main_glob = os.environ["MAIN_GLOB"]
mmproj_glob = os.environ["MMPROJ_GLOB"]

files = list_repo_files(repo)
main_candidates = [f for f in files if f.endswith(".gguf") and "mmproj" not in f.lower()]
mmproj_candidates = [f for f in files if "mmproj" in f.lower() and f.endswith(".gguf")]

def pick(candidates, pattern_hint):
    if not candidates:
        return None
    for tag in ("UD-Q4_K_XL", "Q4_K_M", "Q4_K_S"):
        for c in candidates:
            if tag in c:
                return c
    return sorted(candidates)[0]

main_file = pick(main_candidates, main_glob)
mmproj_file = pick(mmproj_candidates, mmproj_glob)
if not main_file or not mmproj_file:
    raise SystemExit(f"ERROR: could not find gguf/mmproj in {repo}")

for name in (main_file, mmproj_file):
    target = os.path.join(model_dir, os.path.basename(name))
    if os.path.isfile(target) and os.path.getsize(target) > 1_000_000:
        print(f"[qwen9b-models] skip {name} (present)")
        continue
    print(f"[qwen9b-models] downloading {repo}/{name}")
    hf_hub_download(repo, filename=name, local_dir=model_dir)

if not glob.glob(os.path.join(model_dir, "*.gguf")):
    raise SystemExit("ERROR: main GGUF missing after download")
if not glob.glob(os.path.join(model_dir, "*mmproj*.gguf")):
    raise SystemExit("ERROR: mmproj missing after download")
print("[qwen9b-models] OK")
PY

log "staged:"
ls -lh "$MODEL_DIR"/*.gguf 2>/dev/null | sed 's/^/  /'
