#!/usr/bin/env bash
# ws-factory-bench-v2.sh — SHINRAI Benchmark Suite v2 on the WS.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# The single v2 entry point that supersedes the v1 one-off eval scripts
# (ws-factory-pixelrag-tier-eval.sh, ws-factory-vlm-benchmark.sh, ws-factory-vision-abc.sh,
#  run_ai_test_eval.py / factory_bench.py / eud_accuracy.py). See docs/MIGRATION.md.
#
# Usage (WS):
#   bash ops/ws-factory-bench-v2.sh preflight              # validate the stack; abort if down
#   bash ops/ws-factory-bench-v2.sh vision  [--limit N]    # Vision→EUD on handwritten-sketch
#   bash ops/ws-factory-bench-v2.sh full    [--limit N]    # full pipeline over the PDF tiers
#   bash ops/ws-factory-bench-v2.sh capture [--limit N]    # full run + save jobs for offline replay
#   bash ops/ws-factory-bench-v2.sh gate                   # the RELEASE gate (coverage + tier floors + zero false-ready)
#   bash ops/ws-factory-bench-v2.sh report <experiment-dir>  # (re)print / re-gate a stored run
#
# Exit code: non-zero when preflight aborts or the QA gate blocks — usable in CI.
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
BENCH="$REPO/projects/shinrai/factory/benchmark"

# The live stack the benchmark clients speak to (all overridable from the environment).
export FACTORY_GENIUS_URL="${FACTORY_GENIUS_URL:-http://127.0.0.1:8003/v1}"
export FACTORY_URL="${FACTORY_URL:-http://127.0.0.1:8420}"
export FACTORY_AI_TEST_DATASET="${FACTORY_AI_TEST_DATASET:-/mnt/e/ai/datasets/factory/ai-test-data}"
export SHINRAI_UNLIMITED_OCR_URL="${SHINRAI_UNLIMITED_OCR_URL:-http://127.0.0.1:9011}"

MODE="${1:-preflight}"; shift || true
cd "$BENCH"

# Prefer uv (the repo's Python runner); fall back to python3 directly. These lanes
# need only PyYAML (+ httpx for the live HTTP calls), both in the benchmark's extras.
PY=(python3 -m shinrai_bench)
command -v uv >/dev/null 2>&1 && PY=(uv run python -m shinrai_bench)

OV=(--override config/ws.yaml)

case "$MODE" in
  preflight)
    "${PY[@]}" preflight "${OV[@]}" "$@" ;;
  vision)
    "${PY[@]}" run --mode vision_eud --only handwritten_sketch "${OV[@]}" "$@" ;;
  full)
    "${PY[@]}" run --mode full --only ai_test_pdf "${OV[@]}" "$@" ;;
  capture)
    "${PY[@]}" run --mode full --only ai_test_pdf "${OV[@]}" \
      --capture-dir "captures/$(date +%Y%m%d-%H%M)" "$@" ;;
  gate)
    # v2 release gate == v1 ws-factory-pixelrag-tier-eval.sh, now config-driven:
    # full corpus coverage + per-tier quote-ready floors + ZERO false-ready.
    "${PY[@]}" run --mode full --only ai_test_pdf --name release-gate \
      "${OV[@]}" --override config/factory-release.yaml "$@" ;;
  report)
    "${PY[@]}" report "$@" ;;
  *)
    echo "usage: $0 {preflight|vision|full|capture|gate|report} [args]" >&2
    exit 2 ;;
esac
