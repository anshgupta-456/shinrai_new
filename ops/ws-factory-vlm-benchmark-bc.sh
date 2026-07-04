#!/usr/bin/env bash
# ws-factory-vlm-benchmark-bc.sh — download B/C weights, run eval, compare with completed A lane.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
WORK_DIR="${FACTORY_VLM_BENCH_DIR:-/mnt/e/ai/datasets/factory/vlm-benchmark-20260703}"
LOG="${HOME}/.shinrai/vlm-benchmark-bc.log"

log() { printf '[vlm-bc] %s\n' "$*" | tee -a "$LOG"; }

load_hf() {
  if [[ -n "${HF_TOKEN:-}" ]]; then return 0; fi
  if [[ -f "${HOME}/.shinrai/hf.token" ]]; then
    HF_TOKEN="$(python3 -c "print(open('${HOME}/.shinrai/hf.token', encoding='utf-8').read().strip())")"
  elif [[ -f "${HOME}/.shinrai/product.env" ]]; then
    HF_TOKEN="$(python3 - <<'PY'
import re
from pathlib import Path
text = Path.home().joinpath(".shinrai/product.env").read_text(encoding="utf-8")
m = re.search(r"^HF_TOKEN=(.*)$", text, re.M)
print(m.group(1).strip() if m else "")
PY
)"
  fi
  export HF_TOKEN HUGGING_FACE_HUB_TOKEN="${HF_TOKEN:-}"
  [[ -n "${HF_TOKEN:-}" ]] || { log "ERROR: HF_TOKEN missing"; exit 1; }
  log "HF token loaded (${#HF_TOKEN} chars)"
}

export SHINRAI_WS_ROOT="$REPO"
export FACTORY_VLM_BENCH_DIR="$WORK_DIR"
export FACTORY_GENIUS_URL="${FACTORY_GENIUS_URL:-http://127.0.0.1:8003/v1}"
export FACTORY_ERNIE_VL_URL="${FACTORY_ERNIE_VL_URL:-http://127.0.0.1:8007/v1}"
export FACTORY_GENIE_VL_URL="${FACTORY_GENIE_VL_URL:-http://127.0.0.1:8008/v1}"
export FACTORY_INGEST_URL="${FACTORY_INGEST_URL:-http://127.0.0.1:8209}"
export SHINRAI_UNLIMITED_OCR_URL="${SHINRAI_UNLIMITED_OCR_URL:-http://127.0.0.1:9011}"

load_hf

HF_PY="${HF_PYTHON:-/home/dev/.local/share/uv/tools/huggingface-hub/bin/python}"
[[ -x "$HF_PY" ]] || HF_PY="$(command -v python3)"

log "=== download InternVL (C) + ERNIE VL (B) — IPv4-safe snapshot_download ==="
"$HF_PY" "$REPO/ops/ws-hf-download-bc.py" 2>&1 | tee -a "$LOG"

log "=== benchmark ERNIE (68 PDFs) ==="
bash "$REPO/ops/ws-factory-vlm-benchmark.sh" run-ernie 2>&1 | tee -a "$LOG"

log "=== benchmark Genie (68 PDFs) ==="
bash "$REPO/ops/ws-factory-vlm-benchmark.sh" run-genie 2>&1 | tee -a "$LOG"

log "=== A/B/C compare (gemma + ernie + genie) ==="
bash "$REPO/ops/ws-factory-vlm-benchmark.sh" compare-all 2>&1 | tee -a "$LOG"

log "DONE — see $WORK_DIR/vlm_benchmark_leaderboard.json"
