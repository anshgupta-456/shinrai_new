#!/usr/bin/env bash
# run-api-server.sh — boot ONE SHINRAI hermes runtime (the trimmed api_server gateway).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Usage: bash run-api-server.sh <home-dir>
# The home must have been created by mk-home.sh (config.yaml + SOUL.md + .env).
# Binds per the home's .env (loopback + key-required — api_server REFUSES to
# start without API_SERVER_KEY).
set -euo pipefail

SCRIPT_DIR="${BASH_SOURCE[0]%/*}"
[[ "$SCRIPT_DIR" != "${BASH_SOURCE[0]}" ]] || SCRIPT_DIR=.
# shellcheck source=ops/lib/ws-product-env.sh
source "$SCRIPT_DIR/../../../../ops/lib/ws-product-env.sh"
shinrai_reexec_clean_launcher "${BASH_SOURCE[0]}" "$@"
SCRIPT_DIR="$(cd -P -- "$SCRIPT_DIR" && pwd -P)"

HOME_DIR="${1:?home dir (from mk-home.sh)}"
HERE="$SCRIPT_DIR"
HERMES_DIR="$(dirname "$HERE")/hermes"
HERMES_VENV="${SHINRAI_HERMES_VENV:-$HERMES_DIR/.venv}"
# POSIX venv (Linux/macOS/WSL) or Windows Scripts/ layout
if [[ -x "$HERMES_VENV/bin/python" ]]; then
  HERMES_PY="$HERMES_VENV/bin/python"
elif [[ -x "$HERMES_VENV/Scripts/python.exe" ]]; then
  HERMES_PY="$HERMES_VENV/Scripts/python.exe"
elif [[ -x "$HERMES_VENV/Scripts/python" ]]; then
  HERMES_PY="$HERMES_VENV/Scripts/python"
else
  echo "hermes venv missing at $HERMES_VENV — create .venv under agents/hermes" >&2
  exit 1
fi

[ -f "$HOME_DIR/config.yaml" ] || { echo "no config.yaml in $HOME_DIR — run mk-home.sh first" >&2; exit 1; }
[ -f "$HOME_DIR/.env" ] || { echo "no .env in $HOME_DIR — run mk-home.sh first" >&2; exit 1; }

export HERMES_HOME="$HOME_DIR"
# The SHINRAI overlay package (agents/shinrai: soul, moat signer shim,
# mint-only write tools) — hermes loads it via the vendored discovery hooks.
PYTHONPATH="$(dirname "$HERE")${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONPATH
cd "$HERMES_DIR"
exec "$HERMES_PY" -m hermes_cli.main gateway run --replace
