#!/usr/bin/env bash
# h200-hermes-gbrain-bringup.sh — start Hermes :8801 + GBrain :8210 ON H200 (compute plane).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Laptop must NOT run independent Hermes/GBrain. Access via SSH tunnel:
#   localhost:8801 → H200:8801
#   localhost:8210 → H200:8210
#
# Prerequisites on H200: Spark :8900 + genius OpenAI proxy :8910 healthy.
# Usage (on H200, from repo root):
#   bash ops/h200-hermes-gbrain-bringup.sh
#   bash ops/h200-hermes-gbrain-bringup.sh --hermes-only
#   bash ops/h200-hermes-gbrain-bringup.sh --gbrain-only
#   bash ops/h200-hermes-gbrain-bringup.sh --stop
set -euo pipefail

REPO_ROOT="${REPO_ROOT:-$HOME/ansh/shinrai/shinrai_new}"
cd "$REPO_ROOT"

# One runtime per product: hermes state (memory, skills, state.db, cron) is
# process-global, so sharing a home across products would breach Edu-Corp by
# construction - see agents/runtime/mk-home.sh. Default stays corporate so the
# existing invocation is unchanged.
PRODUCT="${SHINRAI_RUNTIME_PRODUCT:-corporate}"
case "$PRODUCT" in
  corporate) DEFAULT_PORT=8801 ;;
  education) DEFAULT_PORT=8802 ;;
  factory)   DEFAULT_PORT=8805 ;;
  *) echo "ERROR: unknown product '$PRODUCT' (corporate|education|factory)" >&2; exit 1 ;;
esac
PRODUCT_UPPER="$(printf '%s' "$PRODUCT" | tr '[:lower:]' '[:upper:]')"
_PORT_VAR="RUNTIME_PORT_${PRODUCT_UPPER}"
HERMES_PORT="${!_PORT_VAR:-$DEFAULT_PORT}"
GBRAIN_PORT="${SHINRAI_GBRAIN_PORT:-8210}"
GENIUS_URL="${SHINRAI_GENIUS_URL:-http://127.0.0.1:8910/v1}"
MODEL="${SHINRAI_GENIUS_MODEL:-shinrai-genius}"
# The `:?` that used to be on the first line aborted the script whenever
# SHINRAI_SPARK_TOKEN was unset, which made the spark-dev-tokens.txt fallback
# below UNREACHABLE — dead code that could never run. That matters because the
# SKU warm path invokes this script from the :8899 daemon, which has no
# interactive environment and therefore no exported token: warming a cold SKU
# failed with `set SHINRAI_SPARK_TOKEN in the environment` and Core surfaced it
# as agent_runtime_unavailable. Resolve from env first, then the 0600 token
# file, and fail closed only if BOTH are absent.
TOKEN="${SHINRAI_SPARK_TOKEN:-}"
if [[ -z "$TOKEN" && -f "$HOME/.shinrai/spark-dev-tokens.txt" ]]; then
  TOKEN="$(awk -F: 'NF && $0 !~ /^#/ {print $1; exit}' "$HOME/.shinrai/spark-dev-tokens.txt" | tr -d '\r')"
fi
TOKEN="${TOKEN:?set SHINRAI_SPARK_TOKEN or provide ~/.shinrai/spark-dev-tokens.txt}"

RUNTIME_ROOT="${SHINRAI_RUNTIME_ROOT:-$HOME/.shinrai/runtime}"
HOME_DIR="$RUNTIME_ROOT/$PRODUCT"
MK="$REPO_ROOT/projects/shinrai/agents/runtime/mk-home.sh"
HERMES_DIR="$REPO_ROOT/projects/shinrai/agents/hermes"
BRAIN_DIR="$REPO_ROOT/projects/shinrai/brain"
LOG_DIR="${H200_SERVICE_LOG_DIR:-$HOME/logs}"
mkdir -p "$LOG_DIR" "$RUNTIME_ROOT" "$HOME/.shinrai"
chmod go-w "$RUNTIME_ROOT" "$HOME/.shinrai" 2>/dev/null || true
umask 077

HERMES_PID_FILE="${SHINRAI_HERMES_PID:-$HOME/.shinrai/hermes-$PRODUCT.pid}"
GBRAIN_PID_FILE="${SHINRAI_GBRAIN_PID:-$HOME/.shinrai/gbrain.pid}"
HERMES_LOG="${SHINRAI_HERMES_LOG:-$LOG_DIR/hermes-$PRODUCT.log}"
GBRAIN_LOG="${SHINRAI_GBRAIN_LOG:-$LOG_DIR/gbrain.log}"
KEY_FILE="${SHINRAI_HERMES_KEY_FILE:-$HOME/.shinrai/runtime-key-$PRODUCT.txt}"

# ── Moat + read-channel secrets (P4·5 moat / E0 read channel) ────────────────
# These were passed to mk-home.sh as EMPTY on fd4 and fd5, and both failures are
# silent, total, and invisible until someone tries the product:
#   · no MOAT_SECRET → every mint tool fails closed. The agent cannot produce an
#     approval draft AT ALL, so approve-then-send has nothing to approve. This
#     is recorded as W0.2f in docs/CORPORATE-RAG-V2-PIPELINE.md ("the moat
#     cannot mint on this deployment") and was left open.
#   · no SERVICE_KEY → every READ tool fails closed (files_list / file_read /
#     brain_search). mk-home.sh says so on stderr: "read tools will fail closed
#     in this home". The agent cannot see a document — which is the whole of E0,
#     and what the overnight grading routine's "read the sheet first" depends on.
#
# Generated once, persisted 0600, and REUSED on every bring-up. Regenerating the
# moat secret on restart would invalidate every pending approval draft in the
# database — the tokens are verified, never re-signed, so a rotated secret
# retroactively destroys the queue rather than just affecting new work.
MOAT_FILE="${SHINRAI_MOAT_SECRET_FILE:-$HOME/.shinrai/moat-secret.txt}"
SERVICE_KEY_FILE="${SHINRAI_SERVICE_KEY_FILE:-$HOME/.shinrai/runtime-service-key.txt}"

ensure_secret() {  # $1 = path, $2 = label — prints the secret on stdout
  if [[ -s "$1" ]]; then tr -d '\r\n' <"$1"; return 0; fi
  local _v
  _v="$(openssl rand -hex 32)"
  (umask 077; printf '%s\n' "$_v" >"$1")
  chmod 600 "$1" 2>/dev/null || true
  echo "[secret] generated $2 → $1 (copy to the product plane; they must MATCH)" >&2
  printf '%s' "$_v"
}

MOAT_SECRET_VALUE="${SHINRAI_MOAT_SECRET:-$(ensure_secret "$MOAT_FILE" MOAT_SECRET)}"
SERVICE_KEY_VALUE="${SHINRAI_RUNTIME_SERVICE_KEY:-$(ensure_secret "$SERVICE_KEY_FILE" SHINRAI_RUNTIME_SERVICE_KEY)}"

# Core owns /internal/read and runs on the PRODUCT plane (the laptop), not here.
# Reaching it from this box needs a REVERSE tunnel — ops/h200-spark-laptop-tunnel.sh
# now opens `-R 3001`. Without that the read tools are registered and authenticated
# but every call fails to connect; with no key at all they never even try. Two
# different failures, both looking like "the agent ignored the document".
export SHINRAI_CORE_INTERNAL_URL="${SHINRAI_CORE_INTERNAL_URL:-http://127.0.0.1:3001/internal/read}"

MODE=all
for arg in "$@"; do
  case "$arg" in
    --hermes-only) MODE=hermes ;;
    --gbrain-only) MODE=gbrain ;;
    --stop)
      if [[ -f "$HERMES_PID_FILE" ]]; then kill "$(cat "$HERMES_PID_FILE")" 2>/dev/null || true; rm -f "$HERMES_PID_FILE"; fi
      if [[ -f "$GBRAIN_PID_FILE" ]]; then kill "$(cat "$GBRAIN_PID_FILE")" 2>/dev/null || true; rm -f "$GBRAIN_PID_FILE"; fi
      fuser -k "${HERMES_PORT}/tcp" 2>/dev/null || true
      fuser -k "${GBRAIN_PORT}/tcp" 2>/dev/null || true
      echo "[h200-hermes-gbrain] stopped"
      exit 0
      ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
  esac
done

listening() { ss -ltn 2>/dev/null | grep -qE ":${1}\\b"; }
http_ok() { curl -sf --max-time 5 "$1" >/dev/null 2>&1; }

start_hermes() {
  if listening "$HERMES_PORT" && http_ok "http://127.0.0.1:${HERMES_PORT}/health"; then
    echo "[ok] Hermes already healthy on :${HERMES_PORT}"
    return 0
  fi

  [[ -f "$MK" ]] || { echo "ERROR: missing $MK" >&2; exit 1; }
  [[ -d "$HERMES_DIR" ]] || { echo "ERROR: missing $HERMES_DIR" >&2; exit 1; }

  if ! curl -sf --max-time 5 -H "Authorization: Bearer ${TOKEN}" "${GENIUS_URL%/}/models" >/dev/null; then
    echo "ERROR: genius proxy not reachable at ${GENIUS_URL} — start ops/h200-genius-openai-proxy.sh" >&2
    exit 1
  fi

  export SHINRAI_SPARK_TOKEN="$TOKEN"
  export OPENAI_API_KEY="$TOKEN"
  export SHINRAI_GENIUS_API_KEY="$TOKEN"
  export SHINRAI_GENIUS_URL="$GENIUS_URL"
  export SHINRAI_GENIUS_MODEL="$MODEL"
  unset SHINRAI_FASTLANE_URL SHINRAI_BE_FASTLANE_URL || true

  # ── Web backend (SEARXNG_URL) ───────────────────────────────────────────────
  # mk-home writes SEARXNG_URL into the home .env ONLY when it is set, and that
  # single line is what lights up the hermes research toolset. Miss it and the
  # composer globe becomes a lie: webGate() tells the model "WEB ACCESS: ENABLED"
  # while web_research has no backend to call, so the turn answers from stale
  # parametric memory instead of the live web — the worst of both worlds.
  #
  # Ensure the service FIRST, so a cold box and the :8899 SKU warm path both get
  # a working backend without anyone starting it by hand. Fail-soft: if SearXNG
  # cannot come up we leave SEARXNG_URL UNSET rather than pointing hermes at a
  # dead port — an honest "no web backend" beats a hanging tool call.
  SEARXNG_URL="${SHINRAI_SEARXNG_URL:-${SEARXNG_URL:-http://127.0.0.1:8230}}"
  if bash "$REPO_ROOT/ops/h200-searxng-bringup.sh" >/dev/null 2>&1     || curl -sf --max-time 10 "${SEARXNG_URL%/}/search?q=ping&format=json" >/dev/null 2>&1; then
    export SEARXNG_URL
    echo "[web] SearXNG backend $SEARXNG_URL"
  else
    unset SEARXNG_URL || true
    echo "[web] WARN: no SearXNG backend — web_research will report searxng_unconfigured" >&2
  fi

  mkdir -p "$HOME_DIR"
  EXISTING_KEY=""
  if [[ -f "$KEY_FILE" ]]; then
    EXISTING_KEY="$(tr -d '\r\n' <"$KEY_FILE")"
  fi

  echo "[mk-home] $HOME_DIR genius=$GENIUS_URL port=$HERMES_PORT"
  API_KEY_OUT="$(
    SHINRAI_RUNTIME_BIND_HOST="${SHINRAI_RUNTIME_BIND_HOST:-127.0.0.1}" \
    bash "$MK" "$HOME_DIR" "$PRODUCT" "$GENIUS_URL" "$HERMES_PORT" "$MODEL" \
      3<<<"${EXISTING_KEY}" 4<<<"${MOAT_SECRET_VALUE}" 5<<<"${SERVICE_KEY_VALUE}"
  )"
  API_KEY_OUT="$(printf '%s' "$API_KEY_OUT" | tr -d '\r\n' | grep -oE '[0-9a-fA-F]{64}' | tail -n1)"
  [[ -n "$API_KEY_OUT" ]] || { echo "ERROR: mk-home printed empty API key" >&2; exit 1; }
  umask 077
  printf '%s\n' "$API_KEY_OUT" >"$KEY_FILE"
  chmod 600 "$KEY_FILE" 2>/dev/null || true
  echo "[key] wrote $KEY_FILE (laptop Core SHINRAI_AGENT_RUNTIME_KEY_${PRODUCT_UPPER})"

  HERMES_PY="$HERMES_DIR/.venv/bin/python"
  UV_BIN="${UV:-$HOME/.local/bin/uv}"
  if [[ ! -x "$HERMES_PY" ]]; then
    echo "[venv] creating hermes .venv"
    (cd "$HERMES_DIR" && "$UV_BIN" venv .venv --python 3.12)
    (cd "$HERMES_DIR" && "$UV_BIN" pip install -e .)
  fi
  # api_server adapter requires aiohttp (not always pulled as a hard dep)
  "$UV_BIN" pip install --python "$HERMES_PY" 'aiohttp>=3.9,<4' >/dev/null
  "$HERMES_PY" -c 'import aiohttp' 2>/dev/null || {
    echo "ERROR: aiohttp missing in hermes venv" >&2
    exit 1
  }

  echo "[start] Hermes gateway :${HERMES_PORT} (direct; no WS product.env)"
  set -a
  # shellcheck disable=SC1090
  source "$HOME_DIR/.env"
  set +a
  export HERMES_HOME="$HOME_DIR"
  export PYTHONPATH="$REPO_ROOT/projects/shinrai/agents${PYTHONPATH:+:$PYTHONPATH}"
  export PYTHONUNBUFFERED=1
  export OPENAI_API_KEY="${OPENAI_API_KEY:-$TOKEN}"
  nohup "$HERMES_PY" -m hermes_cli.main gateway run --replace \
    >"$HERMES_LOG" 2>&1 &
  echo $! >"$HERMES_PID_FILE"

  for i in $(seq 1 60); do
    if http_ok "http://127.0.0.1:${HERMES_PORT}/health"; then
      echo "[ok] Hermes UP :${HERMES_PORT} after ${i}s"
      return 0
    fi
    sleep 1
  done
  echo "ERROR: Hermes not healthy — see $HERMES_LOG" >&2
  tail -40 "$HERMES_LOG" >&2 || true
  exit 1
}

start_gbrain() {
  if [[ "${FORCE_GBRAIN_RESTART:-0}" == "1" ]]; then
    if [[ -f "$GBRAIN_PID_FILE" ]]; then
      kill "$(cat "$GBRAIN_PID_FILE")" 2>/dev/null || true
      rm -f "$GBRAIN_PID_FILE"
    fi
    fuser -k "${GBRAIN_PORT}/tcp" 2>/dev/null || true
    sleep 1
  elif listening "$GBRAIN_PORT" && http_ok "http://127.0.0.1:${GBRAIN_PORT}/health"; then
    echo "[ok] GBrain already healthy on :${GBRAIN_PORT}"
    return 0
  fi

  [[ -d "$BRAIN_DIR" ]] || { echo "ERROR: missing $BRAIN_DIR" >&2; exit 1; }
  if ! curl -sf --max-time 5 -H "Authorization: Bearer ${TOKEN}" "http://127.0.0.1:8900/health/ready" >/dev/null; then
    echo "ERROR: Spark :8900 not ready — run ops/h200-server-bringup.sh" >&2
    exit 1
  fi

  GBRAIN_PY="$BRAIN_DIR/.venv/bin/python"
  if [[ ! -x "$GBRAIN_PY" ]]; then
    echo "[venv] creating gbrain .venv"
    (cd "$BRAIN_DIR" && "${UV:-$HOME/.local/bin/uv}" venv .venv --python 3.12)
    (cd "$BRAIN_DIR" && "${UV:-$HOME/.local/bin/uv}" pip install -e .)
  fi

  DATA_DIR="${SHINRAI_GBRAIN_DATA:-$HOME/.shinrai/gbrain-data}"
  mkdir -p "$DATA_DIR"

  # Retrieval via: spark (gateway :8900, can stick) or direct llama-server
  # engines (:8080 embed / :8081 rerank). Direct is the eval-stable path when
  # Spark bulk pending_completions never drain (inflight=0).
  GBRAIN_RETRIEVAL="${SHINRAI_GBRAIN_RETRIEVAL:-spark}"
  export SHINRAI_GBRAIN_HOST=127.0.0.1
  export SHINRAI_GBRAIN_PORT="$GBRAIN_PORT"
  export SHINRAI_GBRAIN_DATA="$DATA_DIR"
  export SHINRAI_SPARK_TOKEN="$TOKEN"
  export SHINRAI_SPARK_EMBED_MODEL="${SHINRAI_SPARK_EMBED_MODEL:-embed}"
  export SHINRAI_SPARK_RERANK_MODEL="${SHINRAI_SPARK_RERANK_MODEL:-rerank}"
  export SHINRAI_SPARK_RETRIEVAL_WORKLOAD_CLASS="${SHINRAI_SPARK_RETRIEVAL_WORKLOAD_CLASS:-bulk}"
  if [[ "$GBRAIN_RETRIEVAL" == "direct" ]]; then
    echo "[start] GBrain :${GBRAIN_PORT} (embed/rerank → llama-server :8080/:8081)"
    export SHINRAI_EMBED_URL=http://127.0.0.1:8080
    export SHINRAI_EMBED_BACKEND=openai
    export SHINRAI_RERANK_URL=http://127.0.0.1:8081
    export SHINRAI_RERANK_BACKEND=openai
    unset SHINRAI_EMBED_TOKEN || true
  else
    echo "[start] GBrain :${GBRAIN_PORT} (embed/rerank → Spark :8900)"
    export SHINRAI_EMBED_URL=http://127.0.0.1:8900
    export SHINRAI_EMBED_BACKEND=spark
    export SHINRAI_RERANK_URL=http://127.0.0.1:8900
    export SHINRAI_RERANK_BACKEND=spark
    export SHINRAI_EMBED_TOKEN="$TOKEN"
  fi

  nohup "$GBRAIN_PY" -m uvicorn shinrai_gbrain.server:app \
    --host 127.0.0.1 --port "$GBRAIN_PORT" \
    >"$GBRAIN_LOG" 2>&1 &
  echo $! >"$GBRAIN_PID_FILE"

  for i in $(seq 1 45); do
    if http_ok "http://127.0.0.1:${GBRAIN_PORT}/health"; then
      echo "[ok] GBrain UP :${GBRAIN_PORT} after ${i}s"
      return 0
    fi
    sleep 1
  done
  echo "ERROR: GBrain not healthy — see $GBRAIN_LOG" >&2
  tail -40 "$GBRAIN_LOG" >&2 || true
  exit 1
}

case "$MODE" in
  hermes) start_hermes ;;
  gbrain) start_gbrain ;;
  all) start_hermes; start_gbrain ;;
esac

echo "[h200-hermes-gbrain] DONE"
echo "  Hermes  http://127.0.0.1:${HERMES_PORT}/health"
echo "  GBrain  http://127.0.0.1:${GBRAIN_PORT}/health"
echo "  keyfile $KEY_FILE"
echo "  laptop: extend tunnel with -L ${HERMES_PORT}:127.0.0.1:${HERMES_PORT} -L ${GBRAIN_PORT}:127.0.0.1:${GBRAIN_PORT}"
