#!/usr/bin/env bash
# laptop-hermes-cutover-up.sh — mint a laptop Hermes home + start gateway (Git Bash/WSL).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Prerequisites: genius OpenAI proxy reachable (tunnel :8910), Core :3001 optional.
#
# Usage (Git Bash, repo root):
#   bash ops/laptop-hermes-cutover-up.sh
#   bash ops/laptop-hermes-cutover-up.sh --product=education
#   bash ops/laptop-hermes-cutover-up.sh --product=education --stop
#
# Env:
#   SHINRAI_GENIUS_URL   default http://127.0.0.1:8910/v1
#   SHINRAI_SPARK_TOKEN  Bearer for genius proxy (also OPENAI_API_KEY)
#   RUNTIME_PORT_CORPORATE default 8801
#   RUNTIME_PORT_EDUCATION default 8802
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PRODUCT=corporate
STOP=0
for arg in "$@"; do
  case "$arg" in
    --product=*) PRODUCT="${arg#*=}" ;;
    --stop) STOP=1 ;;
    -h|--help)
      sed -n '2,22p' "$0"
      exit 0
      ;;
  esac
done
case "$PRODUCT" in
  corporate|education|factory) ;;
  *) echo "ERROR: --product must be corporate, education or factory (got '$PRODUCT')" >&2; exit 1 ;;
esac

# Prefer repo-local home on Windows (avoids ACL traps under %USERPROFILE%\.shinrai\runtime).
if [[ "$(uname -s 2>/dev/null || true)" == MINGW* ]] || [[ "$(uname -s 2>/dev/null || true)" == MSYS* ]]; then
  RUNTIME_ROOT="${SHINRAI_RUNTIME_ROOT:-$ROOT/.shinrai-runtime}"
else
  RUNTIME_ROOT="${SHINRAI_RUNTIME_ROOT:-$HOME/.shinrai/runtime}"
fi
HOME_DIR="$RUNTIME_ROOT/$PRODUCT"
MK="$ROOT/projects/shinrai/agents/runtime/mk-home.sh"
RUN="$ROOT/projects/shinrai/agents/runtime/run-api-server.sh"
if [[ "$PRODUCT" == "education" ]]; then
  PORT="${RUNTIME_PORT_EDUCATION:-8802}"
elif [[ "$PRODUCT" == "factory" ]]; then
  PORT="${RUNTIME_PORT_FACTORY:-8805}"
else
  PORT="${RUNTIME_PORT_CORPORATE:-8801}"
fi
GENIUS_URL="${SHINRAI_GENIUS_URL:-http://127.0.0.1:8910/v1}"
MODEL="${SHINRAI_GENIUS_MODEL:-shinrai-genius}"
PID_FILE="${SHINRAI_HERMES_PID:-$HOME/.shinrai/hermes-${PRODUCT}.pid}"
LOG_FILE="${SHINRAI_HERMES_LOG:-$HOME/.shinrai/hermes-${PRODUCT}.log}"
KEY_FILE="${SHINRAI_HERMES_KEY_FILE:-$HOME/.shinrai/runtime-key-${PRODUCT}.txt}"

# Load cutover env if present (Windows: $USERPROFILE/.shinrai/spark-cutover.env)
CUTOVER_ENV="${SHINRAI_SPARK_CUTOVER_ENV_FILE:-}"
if [[ -z "$CUTOVER_ENV" ]]; then
  if [[ -f "$HOME/.shinrai/spark-cutover.env" ]]; then
    CUTOVER_ENV="$HOME/.shinrai/spark-cutover.env"
  elif [[ -n "${USERPROFILE:-}" && -f "$USERPROFILE/.shinrai/spark-cutover.env" ]]; then
    CUTOVER_ENV="$USERPROFILE/.shinrai/spark-cutover.env"
  fi
fi
if [[ -n "$CUTOVER_ENV" && -f "$CUTOVER_ENV" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$CUTOVER_ENV"
  set +a
  GENIUS_URL="${SHINRAI_GENIUS_URL:-$GENIUS_URL}"
  if [[ "$PRODUCT" == "education" ]]; then
    PORT="${RUNTIME_PORT_EDUCATION:-$PORT}"
  elif [[ "$PRODUCT" == "factory" ]]; then
    PORT="${RUNTIME_PORT_FACTORY:-$PORT}"
  else
    PORT="${RUNTIME_PORT_CORPORATE:-$PORT}"
  fi
fi

if [[ "$STOP" -eq 1 ]]; then
  if [[ -f "$PID_FILE" ]]; then
    kill "$(cat "$PID_FILE")" 2>/dev/null || true
    rm -f "$PID_FILE"
    echo "[laptop-hermes] stopped $PRODUCT"
  else
    echo "[laptop-hermes] no pid file for $PRODUCT"
  fi
  exit 0
fi

[[ -f "$MK" ]] || { echo "ERROR: missing $MK" >&2; exit 1; }
[[ -f "$RUN" ]] || { echo "ERROR: missing $RUN" >&2; exit 1; }

# Token for genius OpenAI proxy
TOKEN="${SHINRAI_SPARK_TOKEN:-${OPENAI_API_KEY:-}}"
[[ -n "$TOKEN" ]] || {
  echo "ERROR: set SHINRAI_SPARK_TOKEN (or source spark-cutover.env)" >&2
  exit 1
}
export SHINRAI_SPARK_TOKEN="$TOKEN"
export OPENAI_API_KEY="$TOKEN"
export SHINRAI_GENIUS_API_KEY="$TOKEN"
export SHINRAI_GENIUS_URL="$GENIUS_URL"
# Do not wire Qwopus fast-lane on cutover
  unset SHINRAI_FASTLANE_URL || true
  unset SHINRAI_BE_FASTLANE_URL || true
  unset SHINRAI_QWEN9B_DOC_URL || true
  unset FACTORY_QWEN9B_VL_URL || true
  unset FACTORY_QWEN9B_DOC_URL || true
  export SHINRAI_FASTLANE_URL=
  export SHINRAI_BE_FASTLANE_URL=
  export SHINRAI_QWEN9B_DOC_URL=
  export FACTORY_QWEN9B_VL_URL=
  export FACTORY_QWEN9B_DOC_URL=
# Clean launcher forbids ambient RUNTIME_PORT_* (ports come from flags / spark-cutover.env).
unset RUNTIME_PORT_CORPORATE RUNTIME_PORT_EDUCATION RUNTIME_PORT_FACTORY \
  RUNTIME_PORT_CORPORATE_FAST RUNTIME_PORT_EDUCATION_FAST || true

# The genius proxy (the tunnel to the GPU box). The gateway calls it per TURN, not at start: started while the tunnel
# is down, it answers its first turns with a model error and works as soon as the tunnel heals — exactly what it
# already does when the tunnel drops AFTER it started. Refusing to start left the Assistant dead after every VPN drop
# until someone re-ran the bring-up (2026-10-10: all three runtimes down a day after the tunnel had healed). So wait
# a little, then start anyway. SHINRAI_HERMES_REQUIRE_GENIUS=1 restores the refusal.
genius_code() {
  curl -sS -o /dev/null -w '%{http_code}' --max-time 5 \
    -H "Authorization: Bearer ${TOKEN}" \
    "${GENIUS_URL%/v1}/health" 2>/dev/null || true
}
GENIUS_WAIT_S="${SHINRAI_HERMES_GENIUS_WAIT_S:-20}"
genius_deadline=$((SECONDS + GENIUS_WAIT_S))
code="$(genius_code)"
while [[ "$code" != "200" && "$SECONDS" -lt "$genius_deadline" ]]; do
  sleep 2
  code="$(genius_code)"
done
if [[ "$code" == "200" ]]; then
  echo "[ok] genius proxy $GENIUS_URL"
elif [[ "${SHINRAI_HERMES_REQUIRE_GENIUS:-0}" == "1" ]]; then
  echo "ERROR: genius proxy health http=$code at ${GENIUS_URL%/v1}/health" >&2
  echo "  tunnel to the GPU box: bash ops/shinrai-laptop-plane-up.sh" >&2
  exit 1
else
  echo "WARN: genius proxy not answering at ${GENIUS_URL%/v1}/health (http=$code) — starting the gateway anyway;" \
    "turns fail until the tunnel heals, then work without a restart" >&2
fi

mkdir -p "$RUNTIME_ROOT" "$(dirname "$PID_FILE")" "$(dirname "$LOG_FILE")" "$(dirname "$KEY_FILE")"

# Prefer a path Windows CPython accepts (C:/Users/...) when under Git Bash.
mkdir -p "$HOME_DIR"
if command -v cygpath >/dev/null 2>&1; then
  HOME_ABS="$(cygpath -m "$HOME_DIR")"
else
  HOME_ABS="$HOME_DIR"
fi
echo "[runtime] HOME_ABS=$HOME_ABS"

be_env_val() {
  local name="$1"
  local envf="$ROOT/projects/shinrai/BE/.env"
  [[ -f "$envf" ]] || return 0
  grep -E "^${name}=" "$envf" | tail -n1 | cut -d= -f2- | tr -d '\r\n' || true
}

EXISTING_KEY=""
if [[ -f "$KEY_FILE" ]]; then
  EXISTING_KEY="$(tr -d '\r\n' <"$KEY_FILE")"
fi
# Reuse Core's already-wired runtime key so mk-home cannot desync :8802 from BE .env.
if [[ -z "$EXISTING_KEY" ]]; then
  BE_KEY_NAME="SHINRAI_AGENT_RUNTIME_KEY_$(echo "$PRODUCT" | tr '[:lower:]' '[:upper:]')"
  EXISTING_KEY="$(be_env_val "$BE_KEY_NAME")"
fi
EXISTING_MOAT="$(be_env_val SHINRAI_MOAT_SECRET)"
EXISTING_SERVICE="$(be_env_val SHINRAI_RUNTIME_SERVICE_KEY)"
if [[ -z "$EXISTING_SERVICE" ]]; then
  echo "ERROR: SHINRAI_RUNTIME_SERVICE_KEY missing in projects/shinrai/BE/.env — read tools fail closed" >&2
  exit 1
fi

echo "[mk-home] $HOME_ABS genius=$GENIUS_URL port=$PORT product=$PRODUCT"
# FDs 3=api_key 4=moat 5=service — empty api_key mints new; moat omitted on local-first optional
API_KEY_OUT="$(
  SHINRAI_RUNTIME_BIND_HOST="${SHINRAI_RUNTIME_BIND_HOST:-127.0.0.1}" \
  bash "$MK" "$HOME_ABS" "$PRODUCT" "$GENIUS_URL" "$PORT" "$MODEL" \
    3<<<"${EXISTING_KEY}" 4<<<"${EXISTING_MOAT}" 5<<<"${EXISTING_SERVICE}"
)"
# mk-home must print only the key; tolerate accidental path noise by taking last 64 hex.
API_KEY_OUT="$(printf '%s' "$API_KEY_OUT" | tr -d '\r\n' | grep -oE '[0-9a-fA-F]{64}' | tail -n1)"
[[ -n "$API_KEY_OUT" ]] || { echo "ERROR: mk-home printed empty API key" >&2; exit 1; }
printf '%s\n' "$API_KEY_OUT" >"$KEY_FILE"
chmod 600 "$KEY_FILE" 2>/dev/null || true
echo "[ok] runtime key → $KEY_FILE"

if curl -sf --max-time 2 "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1; then
  echo "[skip] hermes already healthy on :${PORT}"
else
  if [[ -f "$PID_FILE" ]]; then
    kill "$(cat "$PID_FILE")" 2>/dev/null || true
    rm -f "$PID_FILE"
  fi
  echo "[start] hermes gateway :${PORT}"
  # Windows CPython needs USERPROFILE/LOCALAPPDATA; clean launcher must keep them.
  if [[ -z "${USERPROFILE:-}" && -n "${HOME:-}" ]] && command -v cygpath >/dev/null 2>&1; then
    export USERPROFILE="$(cygpath -w "$HOME")"
  fi
  export USERPROFILE="${USERPROFILE:-}"
  export HOME="${HOME:-$USERPROFILE}"
  if [[ -z "${LOCALAPPDATA:-}" && -n "${USERPROFILE:-}" ]]; then
    export LOCALAPPDATA="${USERPROFILE}\\AppData\\Local"
  fi
  if [[ -z "${APPDATA:-}" && -n "${USERPROFILE:-}" ]]; then
    export APPDATA="${USERPROFILE}\\AppData\\Roaming"
  fi
  if [[ -z "${HOMEDRIVE:-}" && "${USERPROFILE:-}" =~ ^([A-Za-z]:) ]]; then
    export HOMEDRIVE="${BASH_REMATCH[1]}"
    export HOMEPATH="${USERPROFILE#"$HOMEDRIVE"}"
  fi
  nohup env \
    USERPROFILE="${USERPROFILE:-}" \
    LOCALAPPDATA="${LOCALAPPDATA:-}" \
    APPDATA="${APPDATA:-}" \
    HOMEDRIVE="${HOMEDRIVE:-}" \
    HOMEPATH="${HOMEPATH:-}" \
    HOME="$HOME" \
    HERMES_HOME="$HOME_ABS" \
    bash "$RUN" "$HOME_ABS" >>"$LOG_FILE" 2>&1 &
  echo $! >"$PID_FILE"
  for i in $(seq 1 40); do
    if curl -sf --max-time 1 "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1; then
      echo "[ok] hermes UP :${PORT}"
      break
    fi
    sleep 0.5
    if [[ "$i" -eq 40 ]]; then
      echo "ERROR: hermes did not become healthy — see $LOG_FILE" >&2
      tail -n 40 "$LOG_FILE" >&2 || true
      exit 1
    fi
  done
fi

echo
echo "======== wire Core (restart Core after exporting) ========"
echo "  export SHINRAI_AGENT_RUNTIME_URL_$(echo "$PRODUCT" | tr '[:lower:]' '[:upper:]')=http://127.0.0.1:${PORT}"
echo "  export SHINRAI_AGENT_RUNTIME_KEY_$(echo "$PRODUCT" | tr '[:lower:]' '[:upper:]')=\$(cat $KEY_FILE)"
echo "  # add same two lines to projects/shinrai/BE/.env then restart Core"
echo "  # keyfile: $KEY_FILE (64 hex; do not commit)"
echo
echo "LAPTOP_HERMES_CUTOVER_UP_OK"
