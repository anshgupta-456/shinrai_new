#!/usr/bin/env bash
# laptop-factory-integration-up.sh — M4 Factory integration bring-up + prove.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Ensures Factory CAD plane is up, prints inference dependency status, runs
# integration prove (sample IR → STEP). Does NOT start Spark/Hermes/Core/Qwen
# (those remain optional tunnels / separate lifecycles).
#
# Usage:
#   bash ops/laptop-factory-integration-up.sh           # status + prove
#   bash ops/laptop-factory-integration-up.sh --up      # factory CAD up + prove
#   bash ops/laptop-factory-integration-up.sh --prove   # prove only
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
MODE=all
for arg in "$@"; do
  case "$arg" in
    --up) MODE=up ;;
    --prove) MODE=prove ;;
    --status) MODE=status ;;
    -h|--help) sed -n '2,18p' "$0"; exit 0 ;;
    *) echo "ERROR: unknown arg $arg" >&2; exit 1 ;;
  esac
done

log() { printf '[factory-integration] %s\n' "$*"; }

ensure_factory() {
  if curl -fsS --max-time 2 http://127.0.0.1:8420/health >/dev/null 2>&1 \
    && curl -fsS --max-time 2 http://127.0.0.1:8421/health >/dev/null 2>&1 \
    && curl -fsS --max-time 2 http://127.0.0.1:8422/health >/dev/null 2>&1; then
    log "Factory CAD :8420/:8421/:8422 already healthy"
    return 0
  fi
  log "bringing Factory CAD plane up (M2)"
  bash "$ROOT/ops/laptop-factory-cutover-up.sh" --up
}

status_matrix() {
  cat <<EOF
# Factory integration dependency matrix (Era B)

| Surface        | Role                         | How to warm                                      |
|----------------|------------------------------|--------------------------------------------------|
| Factory CAD    | API/render/compile           | bash ops/laptop-factory-cutover-up.sh --up       |
| Genius :8910   | Designer / QA / Conductor    | H200 proxy + tunnel (h200-laptop-cutover-up)     |
| Spark :8900    | embed/rerank (GBrain)        | H200 Spark + tunnel                              |
| OCR :9010      | Unlimited-OCR / PixelRAG     | H200 sibling + tunnel                            |
| Qwen :8009     | Optional VLM (M3)            | bash ops/laptop-qwen9b-sidecar.sh --tunnel-hint  |
| Core :3001     | Proxies /agent/factory/*     | Start Core with SHINRAI_FACTORY_URL=:8420        |
| Hermes :8801   | Chat/tools (not CAD spine)   | bash ops/laptop-hermes-cutover-up.sh             |

Sample e2e (no Genius required): POST /samples/ja_plate_t10/job → ready + STEP
Upload e2e (needs OCR/Pipeline A; Qwen optional): POST /jobs multipart sketch
EOF
}

run_prove() {
  if command -v npx >/dev/null 2>&1; then
    npx --yes tsx "$ROOT/ops/laptop-factory-integration-prove.ts"
  else
    die_missing_npx
  fi
}

die_missing_npx() {
  echo "ERROR: npx required for prove" >&2
  exit 1
}

case "$MODE" in
  status)
    status_matrix
    bash "$ROOT/ops/laptop-factory-cutover-up.sh" --status || true
    ;;
  up)
    ensure_factory
    status_matrix
    run_prove
    ;;
  prove)
    run_prove
    ;;
  all)
    ensure_factory
    status_matrix
    run_prove
    ;;
esac
