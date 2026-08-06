#!/usr/bin/env bash
# laptop-hermes-cutover-up.sh — mint corporate Hermes home + start gateway on laptop (Git Bash/WSL).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Prerequisites: genius OpenAI proxy reachable (tunnel :8910), Core :3001 optional.
#
# Usage (Git Bash, repo root):
#   bash ops/laptop-hermes-cutover-up.sh
#   bash ops/laptop-hermes-cutover-up.sh --stop
#
# Env:
#   SHINRAI_GENIUS_URL   default http://127.0.0.1:8910/v1
#   SHINRAI_SPARK_TOKEN  Bearer for genius proxy (also OPENAI_API_KEY)
#   RUNTIME_PORT_CORPORATE default 8801
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# Prefer repo-local home on Windows (avoids ACL traps under %USERPROFILE%\.shinrai\runtime).
if [[ "$(uname -s 2>/dev/null || true)" == MINGW* ]] || [[ "$(uname -s 2>/dev/null || true)" == MSYS* ]]; then
  RUNTIME_ROOT="${SHINRAI_RUNTIME_ROOT:-$ROOT/.shinrai-runtime}"
else
  RUNTIME_ROOT="${SHINRAI_RUNTIME_ROOT:-$HOME/.shinrai/runtime}"
fi
HOME_DIR="$RUNTIME_ROOT/corporate"
MK="$ROOT/projects/shinrai/agents/runtime/mk-home.sh"
RUN="$ROOT/projects/shinrai/agents/runtime/run-api-server.sh"
PORT="${RUNTIME_PORT_CORPORATE:-8801}"
GENIUS_URL="${SHINRAI_GENIUS_URL:-http://127.0.0.1:8910/v1}"
MODEL="${SHINRAI_GENIUS_MODEL:-shinrai-genius}"
PID_FILE="${SHINRAI_HERMES_PID:-$HOME/.shinrai/hermes-corporate.pid}"
LOG_FILE="${SHINRAI_HERMES_LOG:-$HOME/.shinrai/hermes-corporate.log}"
KEY_FILE="${SHINRAI_HERMES_KEY_FILE:-$HOME/.shinrai/runtime-key-corporate.txt}"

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
fi

for arg in "$@"; do
  case "$arg" in
    --stop)
      if [[ -f "$PID_FILE" ]]; then
        kill "$(cat "$PID_FILE")" 2>/dev/null || true
        rm -f "$PID_FILE"
        echo "[laptop-hermes] stopped"
      else
        echo "[laptop-hermes] no pid file"
      fi
      exit 0
      ;;
    -h|--help)
      sed -n '2,20p' "$0"
      exit 0
      ;;
  esac
done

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
# Clean launcher forbids ambient RUNTIME_PORT_* (must come from product.env on WS).
unset RUNTIME_PORT_CORPORATE RUNTIME_PORT_EDUCATION \
  RUNTIME_PORT_CORPORATE_FAST RUNTIME_PORT_EDUCATION_FAST || true

# Prove genius proxy
code="$(curl -sS -o /dev/null -w '%{http_code}' --max-time 5 \
  -H "Authorization: Bearer ${TOKEN}" \
  "${GENIUS_URL%/v1}/health" || true)"
if [[ "$code" != "200" ]]; then
  echo "ERROR: genius proxy health http=$code at ${GENIUS_URL%/v1}/health" >&2
  echo "  tunnel + H200: bash ops/h200-laptop-cutover-up.sh" >&2
  exit 1
fi
echo "[ok] genius proxy $GENIUS_URL"

mkdir -p "$RUNTIME_ROOT" "$(dirname "$PID_FILE")" "$(dirname "$LOG_FILE")" "$(dirname "$KEY_FILE")"

# Prefer a path Windows CPython accepts (C:/Users/...) when under Git Bash.
mkdir -p "$HOME_DIR"
if command -v cygpath >/dev/null 2>&1; then
  HOME_ABS="$(cygpath -m "$HOME_DIR")"
else
  HOME_ABS="$HOME_DIR"
fi
echo "[runtime] HOME_ABS=$HOME_ABS"

EXISTING_KEY=""
if [[ -f "$KEY_FILE" ]]; then
  EXISTING_KEY="$(tr -d '\r\n' <"$KEY_FILE")"
fi

echo "[mk-home] $HOME_ABS genius=$GENIUS_URL port=$PORT"
# FDs 3=api_key 4=moat 5=service — empty api_key mints new; moat omitted on local-first optional
API_KEY_OUT="$(
  SHINRAI_RUNTIME_BIND_HOST="${SHINRAI_RUNTIME_BIND_HOST:-127.0.0.1}" \
  bash "$MK" "$HOME_ABS" corporate "$GENIUS_URL" "$PORT" "$MODEL" \
    3<<<"${EXISTING_KEY}" 4<<<"" 5<<<""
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
echo "  export SHINRAI_AGENT_RUNTIME_URL_CORPORATE=http://127.0.0.1:${PORT}"
echo "  export SHINRAI_AGENT_RUNTIME_KEY_CORPORATE=\$(cat $KEY_FILE)"
echo "  # add same two lines to projects/shinrai/BE/.env then restart Core"
echo "  # keyfile: $KEY_FILE (64 hex; do not commit)"
echo
echo "LAPTOP_HERMES_CUTOVER_UP_OK"
