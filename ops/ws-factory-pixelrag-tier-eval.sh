#!/usr/bin/env bash
# PixelRAG tier eval — AIテストデータ 簡単/普通/複雑 via live Factory API.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Usage (WS):
#   bash ops/ws-factory-pixelrag-tier-eval.sh              # all 69 PDFs (3 tiers)
#   bash ops/ws-factory-pixelrag-tier-eval.sh --limit 3    # smoke: 3 per tier
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
DATASET="${FACTORY_AI_TEST_DATASET:-/mnt/e/ai/datasets/factory/ai-test-data}"
WORK_DIR="${FACTORY_PIXELRAG_EVAL_DIR:-/mnt/e/ai/datasets/factory/pixelrag-tier-eval-$(date +%Y%m%d-%H%M)}"
LIMIT="${FACTORY_EVAL_LIMIT:-0}"
LOG="${HOME}/.shinrai/pixelrag-tier-eval.log"

log() { printf '[pixelrag-tier] %s\n' "$*" | tee -a "$LOG"; }
die() { log "ERROR: $*"; exit 1; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --limit) LIMIT="$2"; shift 2 ;;
    --work-dir) WORK_DIR="$2"; shift 2 ;;
    --dataset) DATASET="$2"; shift 2 ;;
    *) die "unknown arg: $1" ;;
  esac
done

mkdir -p "$WORK_DIR" "$(dirname "$LOG")"
[[ -f "$DATASET/manifest.json" ]] || die "missing manifest at $DATASET — run build_ai_test_manifest.py"

log "deps check…"
curl -fsS http://127.0.0.1:8420/health >/dev/null || die "factory :8420 down"
curl -fsS http://127.0.0.1:8009/v1/models >/dev/null || die "qwen9b :8009 down"
curl -fsS http://127.0.0.1:9011/health >/dev/null || die "unlimited-ocr :9011 down"
curl -fsS http://127.0.0.1:8209/health >/dev/null || die "ingest :8209 down"

FACTORY_DIR="$REPO/projects/shinrai/factory"
FACTORY_IMAGE="${FACTORY_EVAL_IMAGE:-shinrai-product-factory:latest}"

LIMIT_ARGS=()
[[ "$LIMIT" != "0" ]] && LIMIT_ARGS=(--limit "$LIMIT")

run_tier() {
  local tier="$1"
  local tier_dir="$WORK_DIR/$tier"
  mkdir -p "$tier_dir"
  log "=== tier: $tier (doc_lane=pixelrag) ==="
  docker run --rm --network host \
    -v "${FACTORY_DIR}:/factory:ro" \
    -v "${DATASET}:/dataset:ro" \
    -v "${tier_dir}:/work" \
    -e PYTHONPATH=/factory/kernel:/factory/vision \
    -e FACTORY_RELEASE_GIT_SHA="$(git -C "$REPO" rev-parse HEAD)" \
    "$FACTORY_IMAGE" \
    python3 /factory/eval/run_ai_test_eval.py \
      --dataset /dataset \
      --tier "$tier" \
      --gate api \
      --factory-url http://127.0.0.1:8420 \
      --api-timeout "${FACTORY_PIPELINE_TIMEOUT:-1800}" \
      --work-dir /work \
      "${LIMIT_ARGS[@]}" \
    2>&1 | tee -a "$LOG" | tee "$tier_dir/run.log"
}

for TIER in easy standard complex; do
  run_tier "$TIER"
done

log "=== SUMMARY ==="
python3 - <<PY
import json
from pathlib import Path
work = Path("$WORK_DIR")
rows = []
for tier in ("easy", "standard", "complex"):
    p = work / tier / "ai_test_report.json"
    if not p.is_file():
        continue
    rep = json.loads(p.read_text())
    s = rep.get("summary", {}).get(tier, {})
    if not s:
        s = next(iter(rep.get("summary", {}).values()), {})
    doc_lanes = set()
    for r in rep.get("results", []):
        if r.get("doc_lane"):
            doc_lanes.add(r["doc_lane"])
    rows.append((tier, s.get("ready", 0), s.get("total", 0), s.get("needs_clarify", 0), s.get("failed", 0), s.get("ready_rate", 0), ",".join(sorted(doc_lanes)) or "?"))
print(f"{'tier':<10} {'ready':>5} {'total':>5} {'clarify':>7} {'fail':>5} {'rate':>6} doc_lane")
for row in rows:
    print(f"{row[0]:<10} {row[1]:>5} {row[2]:>5} {row[3]:>7} {row[4]:>5} {row[5]:>6.1%} {row[6]}")
print(f"report: $WORK_DIR")
if "$LIMIT" == "0":
    expected = int("${FACTORY_EXPECTED_CORPUS_SIZE:-69}")
    total = sum(row[2] for row in rows)
    if total != expected:
        raise SystemExit(f"FAIL terminal coverage: {total}/{expected}")
    rates = {row[0]: row[5] for row in rows}
    minimum = {"easy": 0.8, "standard": 0.6, "complex": 0.4}
    for tier, floor in minimum.items():
        if rates.get(tier, 0) < floor:
            raise SystemExit(f"FAIL {tier} quote-ready rate {rates.get(tier, 0):.1%} < {floor:.1%}")
    false_ready = 0
    for tier in ("easy", "standard", "complex"):
        p = work / tier / "ai_test_report.json"
        if p.is_file():
            false_ready += sum(
                1 for result in json.loads(p.read_text()).get("results", [])
                if (result.get("geometry_honesty") or {}).get("false_ready")
            )
    if false_ready:
        raise SystemExit(f"FAIL false-ready/wrong-CAD: {false_ready}")
PY
