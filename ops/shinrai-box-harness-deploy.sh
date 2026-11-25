#!/usr/bin/env bash
# shinrai-box-harness-deploy.sh — put Shinrai Harness (the code, nothing else) on the GPU box, install it and build it.
#
# Runs on the laptop. Ships the harness checkout's tracked + untracked-but-not-ignored files (never node_modules, build
# output or ignored files such as .env), installs with the repo's pinned pnpm and runs the repo's own full build (the
# gateway needs the libraries; the repo's web app is built along with them and is not used) in a fresh directory
# beside the live one, swapped in only when the build succeeds. The running gateway keeps its loaded code until it is
# restarted:
#   ssh <box> 'bash -s -- stop' <ops/shinrai-box-harness-runtime.sh
# then SHINRAI-START.cmd. See docs/HARNESS-RUNTIME.md.
#
#   SHINRAI_HARNESS_SRC   the harness checkout          default: SHINRAI-HARNESS next to this repo
#   SHINRAI_MODEL_HOST    user@host of the GPU box       default: ~/.shinrai/model-host
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="${SHINRAI_HARNESS_SRC:-$(dirname "$ROOT")/SHINRAI-HARNESS}"
HOST="${SHINRAI_MODEL_HOST:-$(cat "$HOME/.shinrai/model-host" 2>/dev/null || true)}"
[[ -n "$HOST" ]] || { echo "set SHINRAI_MODEL_HOST=user@host (the GPU box)" >&2; exit 2; }
[[ -f "$SRC/backend/packages/shinrai/gateway/package.json" ]] || { echo "no harness gateway under $SRC" >&2; exit 2; }
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=10 ${SHINRAI_SSH_OPTS:-} "$HOST")
# The web build stamps its bundle with the source commit, and the box copy has no .git: the laptop's HEAD is the stamp.
COMMIT="$(git -C "$SRC" rev-parse HEAD)"
[[ "$COMMIT" =~ ^[0-9a-f]{40}$ ]] || { echo "could not read the harness checkout's commit" >&2; exit 2; }

echo "== shipping $SRC ($COMMIT) -> $HOST:~/temp_data/shinrai-harness.new"
# Two steps, because ssh carries one stdin: the archive first, the build script second.
( cd "$SRC" && git ls-files -co --exclude-standard -z | tar --null -T - -cf - ) |
  "${SSH[@]}" 'set -e; N="$HOME/temp_data/shinrai-harness.new"; rm -rf -- "$N"; mkdir -p "$N"; tar -xf - -C "$N"; echo "  [ok] $(find "$N" -type f | wc -l) files"'

{ printf 'SNH_CLIENT_COMMIT_HASH=%q\n' "$COMMIT"; cat <<'BOX'; } | "${SSH[@]}" 'bash -s'
set -euo pipefail
LIVE="$HOME/temp_data/shinrai-harness"
NEW="$LIVE.new"
LOG="$LIVE.build.log"
BIN="$HOME/temp_data/shinrai-harness-bin"
export SNH_CLIENT_COMMIT_HASH COREPACK_ENABLE_DOWNLOAD_PROMPT=0 CI=1
export PATH="$BIN:$HOME/.local/share/pi-node/current/bin:$PATH"
cd "$NEW"
# The repo's build scripts call `pnpm` by name; here it exists only through corepack, at the version the repo pins.
PNPM="$(node -p 'require("./package.json").packageManager')"
mkdir -p "$BIN"
printf '%s\n' '#!/bin/sh' "exec corepack $PNPM \"\$@\"" >"$BIN/pnpm"
chmod 755 "$BIN/pnpm"
echo "  [install] $PNPM"
pnpm install --no-frozen-lockfile >"$LOG" 2>&1 || { tail -n 30 "$LOG" >&2; exit 1; }
echo "  [build] the whole repo (several minutes)"
pnpm run build >>"$LOG" 2>&1 || { grep -E "error|Error" "$LOG" | tail -n 30 >&2; exit 1; }
[[ -f backend/packages/shinrai/gateway/lib/bin.js ]] || { echo "  [FAIL] the build left no gateway bin" >&2; exit 1; }
cd "$HOME"
rm -rf -- "$LIVE.prev"
if [[ -d "$LIVE" ]]; then mv -- "$LIVE" "$LIVE.prev"; fi
mv -- "$NEW" "$LIVE"
rm -f -- "$LOG"
echo "  [ok] built and swapped in at $LIVE (previous build kept at $LIVE.prev)"
BOX
