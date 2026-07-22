#!/usr/bin/env bash
# ws-factory-vision-abc.sh — sequential A/B/C Factory sketch eval on WS.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Runs AIテストデータ through three vision backends (one GPU at a time on 48GB):
#   A  gemma  — Gemma 26B genius :8003 (production default)
#   B  ernie  — ERNIE 4.5 VL Thinking :8007 (FastDeploy wint8)
#   C  genie  — InternVL2.5-8B :8008 (AgiBot Genie Sim eval lane)
#
# Prerequisites:
#   bash ops/ws-factory-ernie-setup.sh download
#   bash ops/ws-factory-genie-setup.sh all
#
# Usage:
#   bash ops/ws-factory-vision-abc.sh --tier easy --limit 3
#   bash ops/ws-factory-vision-abc.sh --backends gemma,genie --limit 5
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
DATASET="${FACTORY_AI_TEST_DATASET:-/mnt/e/ai/datasets/factory/ai-test-data}"
WORK_DIR="${FACTORY_ABC_WORK_DIR:-/tmp/factory-vision-abc}"
TIER=""
LIMIT=""
BACKENDS="gemma,ernie,genie"
LOCAL_RENDER=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --tier) TIER="$2"; shift 2 ;;
    --limit) LIMIT="$2"; shift 2 ;;
    --backends) BACKENDS="$2"; shift 2 ;;
    --dataset) DATASET="$2"; shift 2 ;;
    --work-dir) WORK_DIR="$2"; shift 2 ;;
    --local-render) LOCAL_RENDER="--local-render"; shift ;;
    *) echo "Unknown arg: $1"; exit 2 ;;
  esac
done

log() { printf '[vision-abc] %s\n' "$*"; }

wait_genius() {
  local url="${FACTORY_GENIUS_URL:-http://127.0.0.1:8003/v1}"
  local i
  for i in $(seq 1 90); do
    if curl -sf "${url%/v1}/v1/models" >/dev/null 2>&1; then
      log "genius ready at $url"
      return 0
    fi
    sleep 2
  done
  log "ERROR: genius not healthy at $url after 180s"
  return 1
}

run_backend() {
  local backend="$1"
  log "=== backend: ${backend} ==="
  case "$backend" in
    gemma)
      bash "$REPO/ops/ws-llm-switch.sh" product
      wait_genius || return 1
      ;;
    ernie)
      bash "$REPO/ops/ws-gpu-ernie-window.sh" start
      ;;
    genie)
      bash "$REPO/ops/ws-gpu-genie-window.sh" start
      ;;
    *)
      log "skip unknown backend ${backend}"
      return 0
      ;;
  esac

  local extra=()
  [[ -n "$TIER" ]] && extra+=(--tier "$TIER")
  [[ -n "$LIMIT" ]] && extra+=(--limit "$LIMIT")
  [[ -n "$LOCAL_RENDER" ]] && extra+=($LOCAL_RENDER)

  local genius_url=""
  case "$backend" in
    gemma) genius_url="${FACTORY_GENIUS_URL:-http://127.0.0.1:8003/v1}" ;;
    ernie) genius_url="${FACTORY_ERNIE_VL_URL:-http://127.0.0.1:8007/v1}" ;;
    genie) genius_url="${FACTORY_GENIE_VL_URL:-http://127.0.0.1:8008/v1}" ;;
  esac

  export FACTORY_GENIUS_URL="${FACTORY_GENIUS_URL:-http://127.0.0.1:8003/v1}"
  export FACTORY_INGEST_URL="${FACTORY_INGEST_URL:-http://127.0.0.1:8209}"
  export SHINRAI_UNLIMITED_OCR_URL="${SHINRAI_UNLIMITED_OCR_URL:-http://127.0.0.1:9011}"

  cd "$REPO/projects/shinrai/factory/kernel"
  uv run python ../eval/run_ai_test_eval.py \
    --dataset "$DATASET" \
    --gate hybrid \
    --vision-backend "$backend" \
    --genius-url "$genius_url" \
    --ingest-url "${FACTORY_INGEST_URL:-http://127.0.0.1:8209}" \
    --work-dir "$WORK_DIR/$backend" \
    "${extra[@]}"
}

IFS=',' read -ra BACKEND_ARR <<< "$BACKENDS"
mkdir -p "$WORK_DIR"

for b in "${BACKEND_ARR[@]}"; do
  b="${b// /}"
  [[ -z "$b" ]] && continue
  run_backend "$b" || log "WARN: backend ${b} eval had errors"
done

bash "$REPO/ops/ws-llm-switch.sh" product 2>/dev/null || true
bash "$REPO/ops/ws-gpu-ernie-window.sh" stop 2>/dev/null || true
bash "$REPO/ops/ws-gpu-genie-window.sh" stop 2>/dev/null || true

# Merge per-backend reports into one ABC summary
cd "$REPO/projects/shinrai/factory/kernel"
uv run python - <<'PY' "$WORK_DIR" "$BACKENDS"
import json, sys
from pathlib import Path
work = Path(sys.argv[1])
backends = [b.strip() for b in sys.argv[2].split(",") if b.strip()]
merged = {"mode": "abc", "backends": backends, "summary_by_backend": {}}
for b in backends:
    p = work / b / f"ai_test_report_{b}.json"
    if not p.is_file():
        p = work / b / "ai_test_report.json"
    if not p.is_file() and len(backends) == 1:
        p = work / "ai_test_report.json"
    if p.is_file():
        merged["summary_by_backend"][b] = json.loads(p.read_text())["summary"]
out = work / "vision_abc_report.json"
out.write_text(json.dumps(merged, indent=2) + "\n")
print(f"merged → {out}")
for b, s in merged["summary_by_backend"].items():
    total = sum(v.get("total", 0) for v in s.values())
    ready = sum(v.get("ready", 0) for v in s.values())
    print(f"  {b}: {ready}/{total} ready ({ready/total:.1%})" if total else f"  {b}: (no data)")
PY

log "Done. Report: ${WORK_DIR}/vision_abc_report.json"
