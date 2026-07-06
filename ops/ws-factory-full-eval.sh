#!/usr/bin/env bash
# ws-factory-full-eval.sh — full FACTORY evaluation on WS
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Phases:
#   1. ws-factory-sketch-verify (kernel pytest, IR fixtures, 14 corpus gates, trocr, ai-test-data)
#   2. /samples API smoke (14 verified corpus jobs → ready + preview path)
#
# Usage (WS user dev):
#   bash ops/ws-factory-full-eval.sh
#   FACTORY_SKIP_AI_TEST=1 bash ops/ws-factory-full-eval.sh
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
LOG="${FACTORY_FULL_EVAL_LOG:-/tmp/factory-full-eval.log}"
KERNEL="$REPO/projects/shinrai/factory/kernel"

export FACTORY_GENIUS_URL="${FACTORY_GENIUS_URL:-http://127.0.0.1:8008/v1}"
export FACTORY_GENIE_VL_URL="${FACTORY_GENIE_VL_URL:-http://127.0.0.1:8008/v1}"
export FACTORY_VISION_BACKEND="${FACTORY_VISION_BACKEND:-genie}"
export FACTORY_VISION_MODEL="${FACTORY_VISION_MODEL:-OpenGVLab/InternVL2_5-8B}"
export FACTORY_EVAL_GATE="${FACTORY_EVAL_GATE:-ir,ocr,api,hybrid}"
export FACTORY_SKIP_AI_TEST="${FACTORY_SKIP_AI_TEST:-0}"

log() { printf '[factory-full-eval] %s\n' "$*"; }

exec > >(tee -a "$LOG") 2>&1
log "START log=$LOG"
log "vision=$FACTORY_VISION_BACKEND url=$FACTORY_GENIUS_URL gates=$FACTORY_EVAL_GATE skip_ai_test=$FACTORY_SKIP_AI_TEST"

log "Phase 1: ws-factory-sketch-verify"
bash "$REPO/ops/ws-factory-sketch-verify.sh"

log "Phase 2: /samples API (verified corpus fixtures)"
cd "$KERNEL"
uv sync -q
uv run python - <<'PY'
import sys
import httpx

base = "http://127.0.0.1:8420"
cat = httpx.get(f"{base}/samples", timeout=30).json()
ids = [s["id"] for s in cat.get("samples", [])]
fail = 0
for sid in ids:
    resp = httpx.post(
        f"{base}/samples/{sid}/job",
        headers={"X-Shinrai-Tenant": "factory-eval"},
        timeout=180,
    )
    body = resp.json()
    ok = resp.status_code == 200 and body.get("status") == "ready"
    tag = "PASS" if ok else "FAIL"
    print(f"  [{tag}] samples/{sid}/job status={body.get('status')}")
    if not ok:
        fail += 1
        for e in body.get("errors") or []:
            print(f"         {e}")
print(f"FACTORY samples eval: {len(ids) - fail}/{len(ids)} ready")
sys.exit(1 if fail else 0)
PY

log "ALL PHASES PASSED"
