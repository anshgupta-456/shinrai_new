#!/usr/bin/env bash
# h200-laptop-cutover-up.sh — ONE command for the laptop side of Spark cutover.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# On the laptop (Git Bash / WSL), from the SHINRAI repo root:
#   bash ops/h200-laptop-cutover-up.sh
#
# What it does:
#   1) Starts (or verifies) SSH tunnel → H200 loopback (8900/8910/9010/8211/8209)
#   2) Pulls pack overlay.env and --apply into ~/.shinrai/spark-cutover.env
#   3) Prints the cutover env fragment (genius :8910 + spark embed/rerank + local-first)
#   4) Reminds how to start GBrain :8210 + Core :3001 + laptop Hermes
#   5) Optionally runs ops/h200-laptop-cutover-prove.ts when --prove
#
# Does NOT start H200 services (use bash ops/h200-server-bringup.sh on the server).
# Storage is laptop-local (SHINRAI_LOCAL_FIRST + SHINRAI_DATA_ROOT). Compute is H200.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PROVE=0
for arg in "$@"; do
  case "$arg" in
    --prove) PROVE=1 ;;
    -h|--help)
      sed -n '2,20p' "$0"
      exit 0
      ;;
  esac
done

HOST="${H200_SSH_HOST:-anshgupta456ansh@192.168.2.69}"
TOKEN="${SHINRAI_SPARK_TOKEN:?set SHINRAI_SPARK_TOKEN in the environment}"
export SHINRAI_SPARK_TOKEN="$TOKEN"

listening() {
  local port="$1"
  if command -v ss >/dev/null 2>&1; then
    ss -ltn 2>/dev/null | grep -qE ":${port}\\b" && return 0
  fi
  # Windows Git Bash / fallback: try curl connect
  curl -sf --max-time 1 "http://127.0.0.1:${port}/" >/dev/null 2>&1 && return 0
  # connection refused vs open: probe with bash /dev/tcp when available
  (echo >/dev/tcp/127.0.0.1/"$port") >/dev/null 2>&1
}

tunnel_ok() {
  local code
  code="$(curl -sS -o /dev/null -w '%{http_code}' --max-time 5 \
    -H "Authorization: Bearer ${TOKEN}" \
    "http://127.0.0.1:8900/health/ready" || true)"
  [[ "$code" == "200" ]]
}

echo "LAPTOP CUTOVER UP"
echo "  repo=$ROOT"
echo "  host=$HOST"

if tunnel_ok; then
  echo "[ok] tunnel Spark :8900 ready (Bearer)"
else
  echo "[start] SSH tunnel 8900/8910/9010/8211/8209 → $HOST"
  # Prefer the dedicated tunnel script when bash can background it.
  if [[ -x "$ROOT/ops/h200-spark-laptop-tunnel.sh" ]] || [[ -f "$ROOT/ops/h200-spark-laptop-tunnel.sh" ]]; then
    bash "$ROOT/ops/h200-spark-laptop-tunnel.sh" --background || {
      echo "WARN: background tunnel failed — start manually:"
      echo "  ssh -N -L 8900:127.0.0.1:8900 -L 8910:127.0.0.1:8910 -L 9010:127.0.0.1:9010 -L 8211:127.0.0.1:8211 -L 8209:127.0.0.1:8209 $HOST"
      exit 1
    }
  fi
  for i in $(seq 1 20); do
    if tunnel_ok; then
      echo "[ok] tunnel ready after ${i}s"
      break
    fi
    sleep 1
    if [[ "$i" -eq 20 ]]; then
      echo "ERROR: tunnel not ready — is H200 up? bash ops/h200-server-bringup.sh"
      exit 1
    fi
  done
fi

for port in 9010 8211 8209 8910; do
  if [[ "$port" == "8910" ]]; then
    if curl -sf --max-time 3 -H "Authorization: Bearer ${TOKEN}" \
      "http://127.0.0.1:8910/health" >/dev/null 2>&1; then
      echo "[ok] localhost:8910 genius OpenAI proxy"
    else
      echo "[warn] localhost:8910 genius proxy not healthy — on H200: bash ops/h200-genius-openai-proxy.sh --background"
    fi
  elif curl -sf --max-time 3 "http://127.0.0.1:${port}/health" >/dev/null 2>&1; then
    echo "[ok] localhost:${port} health"
  else
    echo "[warn] localhost:${port} not healthy yet (tunnel up but remote service?)"
  fi
done

# Pack overlay.env lives next to Spark bindings on H200. Pull it so laptop Core
# sources the same SKU pin (there is no Product WS product.env).
LOCAL_OVERLAY="${SHINRAI_PACK_OVERLAY:-$ROOT/deploy/model-plane/overlay.env}"
H200_OVERLAY_REL="${H200_OVERLAY_REL:-ansh/shinrai/shinrai_new/deploy/model-plane/overlay.env}"
if ssh -o BatchMode=yes -o ConnectTimeout=8 "$HOST" "test -f \$HOME/$H200_OVERLAY_REL" 2>/dev/null; then
  mkdir -p "$(dirname "$LOCAL_OVERLAY")"
  if scp -o BatchMode=yes "$HOST:$H200_OVERLAY_REL" "$LOCAL_OVERLAY" 2>/dev/null; then
    echo "[ok] pack overlay from H200 → $LOCAL_OVERLAY"
  else
    echo "[warn] could not scp H200 overlay.env — Core will allow all SKUs"
  fi
else
  echo "[warn] H200 has no overlay.env yet (pack import) — Core allows all SKUs"
fi

echo
echo "[apply] writing ~/.shinrai/spark-cutover.env (SKU pin + local-first + Spark URLs)"
export SHINRAI_PACK_OVERLAY="$LOCAL_OVERLAY"
bash "$ROOT/ops/h200-spark-product-cutover-env.sh" --apply

echo
echo "======== cutover env (source these) ========"
SIL_PRODUCT_OCR_URL=http://127.0.0.1:9010/v1/parse \
  bash "$ROOT/ops/h200-spark-product-cutover-env.sh"
echo "SHINRAI_INGEST_URL=http://127.0.0.1:8209"
echo "SHINRAI_BRAIN_URL=http://127.0.0.1:8210"
echo "SHINRAI_UNLIMITED_OCR_URL=http://127.0.0.1:9010"
echo "# Fast-lane collapsed — do NOT export SHINRAI_FASTLANE_URL"

echo
echo "======== start product plane (separate terminals) ========"
echo "  # GBrain (spark backends) — retrieval compute is H200 :8900"
echo "  cd projects/shinrai/brain && source .venv/bin/activate"
echo "  export SHINRAI_EMBED_URL=http://127.0.0.1:8900 SHINRAI_EMBED_BACKEND=spark"
echo "  export SHINRAI_RERANK_URL=http://127.0.0.1:8900 SHINRAI_RERANK_BACKEND=spark"
echo "  export SHINRAI_SPARK_TOKEN=$TOKEN"
echo "  uvicorn shinrai_gbrain.server:app --host 127.0.0.1 --port 8210"
echo
echo "  # Core BE — storage local, inference Spark/H200"
echo "  cd projects/shinrai/BE"
echo "  set -a; source \$HOME/.shinrai/spark-cutover.env; set +a"
echo "  export SHINRAI_LOCAL_FIRST=1"
echo "  export SHINRAI_DATA_ROOT=\${SHINRAI_DATA_ROOT:-\$HOME/.shinrai/workspaces}"
echo "  export SHINRAI_INGEST_URL=http://127.0.0.1:8209 SHINRAI_BRAIN_URL=http://127.0.0.1:8210"
echo "  export PORT=3001"
echo "  npx tsx src/server.ts"
echo
echo "  # Hermes (genius → :8910). Do NOT use ops/ws-runtime-resync.sh (Product WS product.env)."
echo "  bash ops/laptop-hermes-cutover-up.sh"

if [[ "$PROVE" -eq 1 ]]; then
  echo
  echo "======== prove ========"
  if ! curl -sf --max-time 3 "http://127.0.0.1:3001/health" >/dev/null; then
    echo "ERROR: Core :3001 not up — start it first, then re-run with --prove"
    exit 1
  fi
  if ! curl -sf --max-time 3 "http://127.0.0.1:8210/health" >/dev/null; then
    echo "ERROR: GBrain :8210 not up — start it first, then re-run with --prove"
    exit 1
  fi
  export SHINRAI_SPARK_TOKEN="$TOKEN"
  export SUPABASE_JWT_SECRET="${SUPABASE_JWT_SECRET:?set SUPABASE_JWT_SECRET in the environment}"
  npx --yes tsx "$ROOT/ops/h200-laptop-cutover-prove.ts"
fi

echo
echo "LAPTOP CUTOVER UP OK"
echo "  matrix:     docs/implementation/product-ws-to-spark-local-matrix.md"
echo "  prove later: bash ops/h200-laptop-cutover-up.sh --prove"
echo "  FE API smoke: npx tsx ops/h200-fe-cutover-smoke.ts"
echo "  ingest E2E:  npx tsx ops/h200-live-ingest-e2e-prove.ts"
echo "  H200 side:   bash ops/h200-server-bringup.sh"
echo "  Docker:      bash ops/ws-product-spark-cutover.sh --up"
