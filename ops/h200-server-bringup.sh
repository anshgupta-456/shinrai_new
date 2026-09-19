#!/usr/bin/env bash
# h200-server-bringup.sh — ONE command to bring the H200 compute plane up cleanly.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# On H200 (from the shinrai_new checkout):
#   bash ops/h200-server-bringup.sh
#
# Starts (skip-if-healthy unless FORCE_RESTART=1):
#   REQUIRED: Spark :8900 + Unlimited-OCR :9010 on ONE gpurun (via shinrai-h200-up → h200-1gpu-plane)
#             when this script is called directly, Spark B1 and OCR are each `gpurun -g 1`
#             — prefer ops/shinrai-h200-up.sh so they share a card.
#   REQUIRED: genius OpenAI proxy :8910 (product-plane Bearer shim)
#   WARM:     ingest :8209 (CPU) · ASR :8211 (CPU; fail-soft if models missing) · Paddle :8829 (CPU)
# Does NOT start laptop product plane (Core :3001, FE).
# ALSO starts per-product Hermes runtimes (corporate :8801, education :8802,
# factory :8805) + GBrain :8210 on H200 (compute plane; laptop tunnels only).
# Set SKIP_HERMES_GBRAIN=1 to leave those alone.
#
# Env:
#   FORCE_RESTART=1   — restart even when healthy
#   SKIP_SPARK=1      — leave Spark alone
#   SKIP_GENIUS_PROXY=1 — skip :8910 OpenAI proxy (Hermes cutover will fail)
#   SKIP_OCR=1        — skip Unlimited-OCR
#   SKIP_PADDLE=1     — skip Paddle
#   SKIP_INGEST=1     — skip ingest sidecar
#   SKIP_ASR=1        — skip ASR
#   SKIP_SEARXNG=1    — skip SearXNG :8230 (web_research then has no backend)
#   SKIP_SMOKE=1      — skip platform live cutover smoke after Spark
#   SHINRAI_SPARK_TOKEN / H200_SPARK_TOKEN_IDENTITY — passed through to B1 bringup
set -euo pipefail

REPO_ROOT="${REPO_ROOT:-$HOME/ansh/shinrai/shinrai_new}"
OPS="$REPO_ROOT/ops"
cd "$REPO_ROOT"

FORCE_RESTART="${FORCE_RESTART:-0}"
SKIP_SPARK="${SKIP_SPARK:-0}"
SKIP_GENIUS_PROXY="${SKIP_GENIUS_PROXY:-0}"
SKIP_OCR="${SKIP_OCR:-0}"
SKIP_PADDLE="${SKIP_PADDLE:-0}"
SKIP_INGEST="${SKIP_INGEST:-0}"
SKIP_ASR="${SKIP_ASR:-0}"
SKIP_SEARXNG="${SKIP_SEARXNG:-0}"
SKIP_SMOKE="${SKIP_SMOKE:-0}"
SKIP_HERMES_GBRAIN="${SKIP_HERMES_GBRAIN:-0}"

die() { echo "ERROR: $*" >&2; exit 1; }
need() { [[ -f "$1" ]] || die "missing $1"; }

need "$OPS/h200-spark-b1-bringup.sh"
need "$OPS/h200-genius-openai-proxy.sh"
need "$OPS/h200-unlimited-ocr-bringup.sh"
need "$OPS/h200-paddle-ocr-bringup.sh"
need "$OPS/h200-ingest-bringup.sh"
need "$OPS/h200-asr-bringup.sh"
need "$OPS/h200-searxng-bringup.sh"
need "$OPS/h200-server-port-audit.sh"

spark_token() {
  local tok="${SHINRAI_SPARK_TOKEN:-}"
  if [[ -z "$tok" && -f "$HOME/.shinrai/spark-dev-tokens.txt" ]]; then
    tok="$(awk -F: 'NF && $0 !~ /^#/ {print $1; exit}' "$HOME/.shinrai/spark-dev-tokens.txt" | tr -d '\r')"
  fi
  if [[ -z "$tok" ]]; then
    tok="<redacted: rotate and supply via environment>"
  fi
  printf '%s' "$tok"
}

AUTH_HDR=()
_tok="$(spark_token)"
if [[ -n "$_tok" ]]; then
  AUTH_HDR=(-H "Authorization: Bearer ${_tok}")
  export SHINRAI_SPARK_TOKEN="$_tok"
fi

listening() {
  local port="$1"
  ss -ltn 2>/dev/null | grep -qE ":${port}\\b"
}

http_ok() {
  local url="$1"
  shift
  curl -sf --max-time 5 "$@" "$url" >/dev/null 2>&1
}

healthy_or() {
  # healthy_or PORT URL [curl extra args...]
  local port="$1" url="$2"
  shift 2
  if [[ "$FORCE_RESTART" == "1" ]]; then
    return 1
  fi
  listening "$port" || return 1
  local body
  body="$(curl -sf --max-time 5 "$@" "$url" 2>/dev/null || true)"
  [[ -n "$body" ]] || return 1
  # Unlimited-OCR: require model_loaded=true (HTTP healthy alone is not enough)
  if [[ "$port" == "9010" ]]; then
    echo "$body" | grep -q 'model_loaded.: *true'
    return $?
  fi
  return 0
}

run_step() {
  local title="$1"
  shift
  echo
  echo "======== $title ========"
  "$@"
}

echo "H200 SERVER BRINGUP — one command"
echo "  repo=$REPO_ROOT"
echo "  force_restart=$FORCE_RESTART"
echo "  $(date -u +%Y-%m-%dT%H:%M:%SZ)"

# --- CPU OCR first (ingest depends on it) ---
if [[ "$SKIP_PADDLE" != "1" ]]; then
  if healthy_or 8829 "http://127.0.0.1:8829/health"; then
    echo "[skip] paddle :8829 already healthy"
  else
    run_step "PaddleOCR-jpn :8829" bash "$OPS/h200-paddle-ocr-bringup.sh"
  fi
else
  echo "[skip] paddle (SKIP_PADDLE=1)"
fi

# --- Product OCR (GPU) — default 1 GPU (gpurun -g count); override with GPU_ID=N ---
if [[ "$SKIP_OCR" != "1" ]]; then
  if healthy_or 9010 "http://127.0.0.1:9010/health"; then
    echo "[skip] unlimited-ocr :9010 already healthy"
  else
    export GPU_ID="${GPU_ID:-1}"
    echo "[ocr] GPU_ID=$GPU_ID (gpurun GPU count)"
    run_step "Unlimited-OCR :9010" bash "$OPS/h200-unlimited-ocr-bringup.sh"
  fi
else
  echo "[skip] unlimited-ocr (SKIP_OCR=1)"
fi

# --- Ingest sidecar (CPU) ---
if [[ "$SKIP_INGEST" != "1" ]]; then
  if healthy_or 8209 "http://127.0.0.1:8209/health"; then
    echo "[skip] ingest :8209 already healthy"
  else
    run_step "ingest sidecar :8209" bash "$OPS/h200-ingest-bringup.sh"
  fi
else
  echo "[skip] ingest (SKIP_INGEST=1)"
fi

# --- ASR (CPU, warm / fail-soft) ---
if [[ "$SKIP_ASR" != "1" ]]; then
  if healthy_or 8211 "http://127.0.0.1:8211/health"; then
    echo "[skip] asr :8211 already healthy"
  else
    echo
    echo "======== ASR :8211 (warm) ========"
    if bash "$OPS/h200-asr-bringup.sh"; then
      echo "asr OK"
    else
      rc=$?
      echo "WARN: ASR bringup exited $rc — continuing (warm, not required for Spark cutover)"
    fi
  fi
else
  echo "[skip] asr (SKIP_ASR=1)"
fi

# --- SearXNG :8230 (CPU, warm / fail-soft) ---
# The only web backend in the artifact. Hermes lights up its research toolset
# solely on SEARXNG_URL, so without this the assistant's globe button is a
# no-op: the model is told web is enabled and then has nothing to call.
# Fail-soft on purpose — a metasearch outage must not block the AI plane.
if [[ "$SKIP_SEARXNG" != "1" ]]; then
  if bash "$OPS/h200-searxng-bringup.sh"; then
    echo "searxng OK"
  else
    echo "WARN: SearXNG :8230 not up — web_research will report no backend"
  fi
else
  echo "[skip] searxng (SKIP_SEARXNG=1)"
fi

# --- Spark B1 (GPU1) — last / heaviest ---
if [[ "$SKIP_SPARK" != "1" ]]; then
  if healthy_or 8900 "http://127.0.0.1:8900/health/ready" "${AUTH_HDR[@]}"; then
    echo "[skip] spark :8900 already ready (token identity)"
    if [[ "$SKIP_SMOKE" != "1" ]]; then
      echo "======== platform smoke (already-up Spark) ========"
      bash "$OPS/h200-platform-live-cutover-smoke.sh" || echo "WARN: smoke failed (Spark still up)"
    fi
  else
    run_step "Spark B1 :8900 (token identity + embed/rerank/genius)" \
      bash "$OPS/h200-spark-b1-bringup.sh"
  fi
else
  echo "[skip] spark (SKIP_SPARK=1)"
fi

# --- Genius OpenAI proxy (product-plane; Spark ABI untouched) ---
# Gated ONLY on SKIP_GENIUS_PROXY. It used to also require SKIP_SPARK != 1,
# which conflated two different things: SKIP_SPARK means "Spark is already
# running, leave it alone" — it does not mean "do not start the proxy". The
# proxy is a separate CPU-side Bearer shim with no GPU involvement.
# The effect was that ops/shinrai-h200-up.sh, whose whole design is to start
# Spark via the 1-GPU plane and then `export SKIP_SPARK=1` before calling this
# script for the "CPU remainder: paddle · ingest · ASR · genius proxy · Hermes",
# silently skipped the one thing it had just announced. Hermes then died on
# "genius proxy not reachable at :8910" and the bringup aborted before Hermes
# and GBrain — so the documented one-command path could never complete.
if [[ "$SKIP_GENIUS_PROXY" != "1" ]]; then
  if curl -sf --max-time 3 "${AUTH_HDR[@]}" "http://127.0.0.1:8910/health" >/dev/null 2>&1; then
    echo "[skip] genius OpenAI proxy :8910 already healthy"
  else
    run_step "genius OpenAI proxy :8910" bash "$OPS/h200-genius-openai-proxy.sh" --background
  fi
else
  echo "[skip] genius OpenAI proxy (SKIP_GENIUS_PROXY=1)"
fi

# --- Hermes + GBrain on H200 (laptop accesses via SSH tunnel only) ---
#
# ONE RUNTIME PER PRODUCT. Hermes keeps memory, skills, state.db and cron
# process-global, so a shared runtime would breach Edu-Corp separation by
# construction (agents/runtime/mk-home.sh). Core resolves each product with
# SHINRAI_AGENT_RUNTIME_URL_<PRODUCT> and refuses to fall back, so a product
# whose runtime is missing answers 503 rather than borrowing another's.
# Corporate runs first and also brings up GBrain; the rest are hermes-only.
if [[ "$SKIP_HERMES_GBRAIN" != "1" ]]; then
  need "$OPS/h200-hermes-gbrain-bringup.sh"
  run_step "Hermes :8801 (corporate) + GBrain :8210 (H200-hosted)" \
    bash "$OPS/h200-hermes-gbrain-bringup.sh"
  if [[ "${SHINRAI_HERMES_SKU_MUTEX:-1}" == "1" ]]; then
    # One Hermes hot. Education/Factory stay cold until Core POSTs :8899/v1/runtime/warm.
    need "$OPS/h200-hermes-sku-mutex.sh"
    _mutex_sku="${SHINRAI_HERMES_SKU_DEFAULT:-corporate}"
    run_step "Hermes SKU mutex (hot=${_mutex_sku}; siblings cold)" \
      bash "$OPS/h200-hermes-sku-mutex.sh" warm "$_mutex_sku" --with-server
  else
    for _rt_product in education factory; do
      run_step "Hermes $_rt_product runtime" \
        env SHINRAI_RUNTIME_PRODUCT="$_rt_product" \
        bash "$OPS/h200-hermes-gbrain-bringup.sh" --hermes-only
    done
  fi
else
  echo "[skip] hermes/gbrain (SKIP_HERMES_GBRAIN=1)"
fi

echo
echo "======== port audit ========"
# Audit needs Bearer for Spark under token mode
export SHINRAI_SPARK_TOKEN
bash "$OPS/h200-server-port-audit.sh"

echo
echo "H200 SERVER BRINGUP OK"
echo "  Laptop next: ensure SSH tunnel (ops/h200-spark-laptop-tunnel.sh) then Core :3001"
echo "  Hermes/GBrain: H200-hosted — do NOT start ops/laptop-hermes-cutover-up.sh / laptop GBrain compose"
echo "  Env:         source <(bash ops/h200-spark-product-cutover-env.sh)"
echo "  Topology:    docs/architecture/sdk/laptop-h200-topology-correction.md"
echo "  Matrix:      docs/implementation/product-ws-to-spark-local-matrix.md"
