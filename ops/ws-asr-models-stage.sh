#!/usr/bin/env bash
# ws-asr-models-stage.sh — download kotoba + faster-whisper CT2 models for shinrai-asr.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
# Run ON the WS (WSL user dev). Idempotent — skips dirs that already have model.bin.
set -euo pipefail

ASR_DIR="${SHINRAI_ASR_MODELS_HOST:-/mnt/d/models/asr}"
mkdir -p "$ASR_DIR"

log() { printf '[asr-models] %s\n' "$*"; }

need() {
  local name="$1"
  [[ -f "$ASR_DIR/$name/model.bin" ]]
}

if need kotoba-whisper-v2.0-faster && need faster-whisper-large-v3-turbo-ct2; then
  log "both whisper models already staged under $ASR_DIR"
  exit 0
fi

if ! python3 -c 'import huggingface_hub' 2>/dev/null; then
  log "bootstrapping huggingface_hub in a temp venv…"
  VENV="$(mktemp -d /tmp/asr-hf-XXXX)"
  python3 -m venv "$VENV"
  "$VENV/bin/pip" install -q 'huggingface_hub>=0.26'
  export PATH="$VENV/bin:$PATH"
fi

export ASR_DIR
python3 - <<'PY'
import os
from huggingface_hub import snapshot_download

base = os.environ["ASR_DIR"]
pairs = [
    ("kotoba-tech/kotoba-whisper-v2.0-faster", "kotoba-whisper-v2.0-faster"),
    ("deepdml/faster-whisper-large-v3-turbo-ct2", "faster-whisper-large-v3-turbo-ct2"),
]
for repo, name in pairs:
    target = os.path.join(base, name)
    if os.path.isfile(os.path.join(target, "model.bin")):
        print(f"[asr-models] skip {name} (model.bin present)")
        continue
    print(f"[asr-models] downloading {repo} → {target}")
    snapshot_download(repo, local_dir=target)
    if not os.path.isfile(os.path.join(target, "model.bin")):
        raise SystemExit(f"ERROR: {name} missing model.bin after download")
PY

log "whisper models staged:"
ls -la "$ASR_DIR" | sed 's/^/  /'
