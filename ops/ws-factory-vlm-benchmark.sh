#!/usr/bin/env bash
# ws-factory-vlm-benchmark.sh — full client-corpus VLM A/B/C benchmark on WS.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Evaluates on AIテストデータ (69 customer PDFs: easy/standard/complex):
#   A gemma  — Gemma 26B-A4B QAT + TurboQuant KV (:8003, production stack)
#   B ernie  — ERNIE-4.5-VL-28B-A3B-Thinking FastDeploy wint8 (:8007)
#   C genie  — InternVL2.5-8B AgiBot Genie Sim lane (:8008)
#
# Metrics: ready_rate, verify_score, elapsed_s (p50/p95), per-tier breakdown.
# Output:  $WORK_DIR/vlm_benchmark_leaderboard.json
#
# Usage:
#   bash ops/ws-factory-vlm-benchmark.sh stage     # copy corpus to E:
#   bash ops/ws-factory-vlm-benchmark.sh download    # ERNIE + Genie weights
#   bash ops/ws-factory-vlm-benchmark.sh run       # full ABC (hours)
#   bash ops/ws-factory-vlm-benchmark.sh run-gemma # A only (fastest path)
#   bash ops/ws-factory-vlm-benchmark.sh status
#   bash ops/ws-factory-vlm-benchmark.sh leaderboard
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
DATASET="${FACTORY_AI_TEST_DATASET:-/mnt/e/ai/datasets/factory/ai-test-data}"
WORK_DIR="${FACTORY_VLM_BENCH_DIR:-/mnt/e/ai/datasets/factory/vlm-benchmark-$(date +%Y%m%d)}"
LOG="${HOME}/.shinrai/vlm-benchmark.log"
# Client CAD tiers only (exclude 1-page input guide)
TIERS="easy,standard,complex"
BACKENDS="${FACTORY_VLM_BACKENDS:-gemma,ernie,genie}"
MAC_CORPUS="${FACTORY_MAC_AI_TEST:-}"

log() { printf '[vlm-bench] %s\n' "$*" | tee -a "$LOG"; }

stage_corpus() {
  mkdir -p "$(dirname "$DATASET")"
  if [[ -f "$DATASET/manifest.json" ]]; then
    n=$(python3 -c "import json; print(json.load(open('$DATASET/manifest.json'))['sample_count'])")
    log "corpus already at $DATASET ($n samples)"
    return 0
  fi
  local src=""
  if [[ -d "$REPO/output/factory-datasets/ai-test-data" && -f "$REPO/output/factory-datasets/ai-test-data/manifest.json" ]]; then
    src="$REPO/output/factory-datasets/ai-test-data"
  elif [[ -n "$MAC_CORPUS" && -d "$MAC_CORPUS" ]]; then
    src="$MAC_CORPUS"
  fi
  if [[ -z "$src" ]]; then
    log "ERROR: no ai-test-data — copy to $REPO/output/factory-datasets/ai-test-data or set FACTORY_MAC_AI_TEST"
    exit 1
  fi
  log "staging $src → $DATASET"
  mkdir -p "$DATASET"
  rsync -a --delete "$src/" "$DATASET/" 2>/dev/null || cp -a "$src/." "$DATASET/"
  log "staged $(find "$DATASET" -name '*.pdf' | wc -l | tr -d ' ') PDFs"
}

download_weights() {
  log "ERNIE weights (B lane)…"
  bash "$REPO/ops/ws-factory-ernie-setup.sh" download >>"$LOG" 2>&1 || log "WARN: ERNIE download failed — see log"
  log "Genie/InternVL weights (C lane)…"
  bash "$REPO/ops/ws-factory-genie-setup.sh" download >>"$LOG" 2>&1 || log "WARN: Genie download failed — see log"
}

run_benchmark() {
  local backends="$1"
  mkdir -p "$WORK_DIR"
  export FACTORY_GENIUS_URL="${FACTORY_GENIUS_URL:-http://127.0.0.1:8003/v1}"
  export FACTORY_ERNIE_VL_URL="${FACTORY_ERNIE_VL_URL:-http://127.0.0.1:8007/v1}"
  export FACTORY_GENIE_VL_URL="${FACTORY_GENIE_VL_URL:-http://127.0.0.1:8008/v1}"
  export FACTORY_INGEST_URL="${FACTORY_INGEST_URL:-http://127.0.0.1:8209}"
  export SHINRAI_UNLIMITED_OCR_URL="${SHINRAI_UNLIMITED_OCR_URL:-http://127.0.0.1:9011}"
  log "benchmark backends=$backends tiers=$TIERS dataset=$DATASET work=$WORK_DIR"
  export FACTORY_ABC_WORK_DIR="$WORK_DIR"
  export FACTORY_AI_TEST_DATASET="$DATASET"
  bash "$REPO/ops/ws-factory-vision-abc.sh" \
    --backends "$backends" \
    --tier "$TIERS" \
    --work-dir "$WORK_DIR" \
    --dataset "$DATASET" \
    ${FACTORY_VLM_LOCAL_RENDER:+--local-render} \
    2>&1 | tee -a "$LOG"
  cd "$REPO/projects/shinrai/factory/kernel"
  uv run python ../eval/compare_vlm_benchmark.py \
    --work-dir "$WORK_DIR" \
    --backends "$backends" \
    -o "$WORK_DIR/vlm_benchmark_leaderboard.json"
  log "leaderboard → $WORK_DIR/vlm_benchmark_leaderboard.json"
}

status() {
  echo "=== VLM benchmark status ==="
  echo "Dataset: $DATASET"
  if [[ -f "$DATASET/manifest.json" ]]; then
    python3 -c "import json; m=json.load(open('$DATASET/manifest.json')); print(' samples:', m['sample_count'], m.get('by_tier'))"
  else
    echo "  (not staged)"
  fi
  echo "Work dir: $WORK_DIR"
  echo "Log: $LOG"
  for b in gemma ernie genie; do
    p="$WORK_DIR/$b/ai_test_report.json"
    [[ -f "$WORK_DIR/$b/ai_test_report_${b}.json" ]] && p="$WORK_DIR/$b/ai_test_report_${b}.json"
    if [[ -f "$p" ]]; then
      python3 -c "
import json
r=json.load(open('$p'))
res=r.get('results',[])
ready=sum(1 for x in res if x.get('ok'))
print('  $b:', ready, '/', len(res), 'ready')
"
    else
      echo "  $b: not run"
    fi
  done
  [[ -f "$WORK_DIR/vlm_benchmark_leaderboard.json" ]] && cat "$WORK_DIR/vlm_benchmark_leaderboard.json" | head -40
}

case "${1:-status}" in
  stage) stage_corpus ;;
  download) download_weights ;;
  run) stage_corpus; run_benchmark "$BACKENDS" ;;
  run-gemma) stage_corpus; run_benchmark "gemma" ;;
  run-ernie) stage_corpus; run_benchmark "ernie" ;;
  run-genie) stage_corpus; run_benchmark "genie" ;;
  leaderboard)
    cd "$REPO/projects/shinrai/factory/kernel"
    uv run python ../eval/compare_vlm_benchmark.py --work-dir "$WORK_DIR" --backends "$BACKENDS"
    ;;
  compare-all)
    cd "$REPO/projects/shinrai/factory/kernel"
    uv run python ../eval/compare_vlm_benchmark.py \
      --work-dir "$WORK_DIR" \
      --backends "gemma,ernie,genie" \
      -o "$WORK_DIR/vlm_benchmark_leaderboard.json"
    log "full A/B/C leaderboard → $WORK_DIR/vlm_benchmark_leaderboard.json"
    ;;
  status) status ;;
  *)
    echo "Usage: $0 {stage|download|run|run-gemma|run-ernie|run-genie|leaderboard|compare-all|status}"
    exit 2
    ;;
esac
