#!/usr/bin/env bash
# Start Core BE :3001 with Spark cutover + Hermes corporate runtime (laptop).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BE="$ROOT/projects/shinrai/BE"
PID_FILE="${SHINRAI_CORE_PID:-$HOME/.shinrai/core-be.pid}"
LOG_FILE="${SHINRAI_CORE_LOG:-$HOME/.shinrai/core-be.log}"
KEY_FILE="${SHINRAI_HERMES_KEY_FILE:-}"
if [[ -z "$KEY_FILE" ]]; then
  if [[ -f "$HOME/.shinrai/runtime-key-corporate.txt" ]]; then
    KEY_FILE="$HOME/.shinrai/runtime-key-corporate.txt"
  elif [[ -n "${USERPROFILE:-}" && -f "$USERPROFILE/.shinrai/runtime-key-corporate.txt" ]]; then
    KEY_FILE="$USERPROFILE/.shinrai/runtime-key-corporate.txt"
  fi
fi

CUTOVER_ENV=""
if [[ -f "$HOME/.shinrai/spark-cutover.env" ]]; then
  CUTOVER_ENV="$HOME/.shinrai/spark-cutover.env"
elif [[ -n "${USERPROFILE:-}" && -f "$USERPROFILE/.shinrai/spark-cutover.env" ]]; then
  CUTOVER_ENV="$USERPROFILE/.shinrai/spark-cutover.env"
fi

if curl -sf --max-time 2 "http://127.0.0.1:3001/health" >/dev/null 2>&1; then
  echo "[skip] core already healthy :3001"
  echo "LAPTOP_CORE_UP_OK"
  exit 0
fi

[[ -d "$BE" ]] || { echo "ERROR: missing $BE" >&2; exit 1; }
[[ -n "$CUTOVER_ENV" && -f "$CUTOVER_ENV" ]] || { echo "ERROR: missing spark-cutover.env" >&2; exit 1; }
[[ -n "$KEY_FILE" && -f "$KEY_FILE" ]] || { echo "ERROR: missing hermes runtime key file" >&2; exit 1; }

set -a
# shellcheck disable=SC1090
source "$CUTOVER_ENV"
set +a

export PORT="${PORT:-3001}"
export SHINRAI_BRAIN_URL="${SHINRAI_BRAIN_URL:-http://127.0.0.1:8210}"
export SHINRAI_INGEST_URL="${SHINRAI_INGEST_URL:-http://127.0.0.1:8209}"
export SHINRAI_UNLIMITED_OCR_URL="${SHINRAI_UNLIMITED_OCR_URL:-http://127.0.0.1:9010}"
export SHINRAI_AGENT_RUNTIME_URL_CORPORATE="${SHINRAI_AGENT_RUNTIME_URL_CORPORATE:-http://127.0.0.1:8801}"
export SHINRAI_AGENT_RUNTIME_KEY_CORPORATE="$(tr -d '\r\n' <"$KEY_FILE")"
# Explicit empties / fail-soft optionals — do NOT enable SIL strangler
export SHINRAI_FASTLANE_URL=
export SHINRAI_BE_FASTLANE_URL=
export SHINRAI_QWEN9B_DOC_URL=
unset SIL_ORCHESTRATOR || true
# Prove JWT alignment (BE .env already matches; export only if unset)
export SUPABASE_JWT_SECRET="${SUPABASE_JWT_SECRET:-live-ingest-prove-jwt-secret-32chars!!}"

mkdir -p "$(dirname "$PID_FILE")" "$(dirname "$LOG_FILE")"
cd "$BE"

# Prefer workspace-local tsx
TSX_BIN=""
if [[ -x "$ROOT/projects/shinrai/node_modules/.bin/tsx" ]]; then
  TSX_BIN="$ROOT/projects/shinrai/node_modules/.bin/tsx"
elif [[ -x "$BE/node_modules/.bin/tsx" ]]; then
  TSX_BIN="$BE/node_modules/.bin/tsx"
elif [[ -x "$ROOT/projects/shinrai/node_modules/.bin/tsx.cmd" ]]; then
  TSX_BIN="$ROOT/projects/shinrai/node_modules/.bin/tsx.cmd"
fi

echo "[start] core :3001 brain=$SHINRAI_BRAIN_URL genius=${SHINRAI_GENIUS_URL:-} spark=${SHINRAI_SPARK_URL:-}"
if [[ -n "$TSX_BIN" ]]; then
  nohup "$TSX_BIN" src/server.ts >>"$LOG_FILE" 2>&1 &
else
  nohup npx --yes tsx src/server.ts >>"$LOG_FILE" 2>&1 &
fi
echo $! >"$PID_FILE"

for i in $(seq 1 60); do
  if curl -sf --max-time 1 "http://127.0.0.1:3001/health" >/dev/null 2>&1; then
    echo "[ok] core UP :3001"
    echo "LAPTOP_CORE_UP_OK"
    exit 0
  fi
  sleep 0.5
done
echo "ERROR: core did not become healthy — see $LOG_FILE" >&2
tail -n 60 "$LOG_FILE" >&2 || true
exit 1
