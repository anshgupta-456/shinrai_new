#!/usr/bin/env bash
# shinrai-fe-build-on-box.sh — build the page server on the GPU box; the laptop only serves the result.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# User rule (2026-11-26): every processing task runs on the server; the laptop runs only its own part. The page
# server's `next build` took ~5 min and three tries on the laptop at its memory limit; on the box it takes ~70 s.
#   1. copy the code (never .env*, data or databases) with ops/shinrai-box-tests.sh sync
#   2. `next build` in the box's copy (same lockfile, same next.config.ts defaults as the laptop)
#   3. fetch only the output (no cache, no standalone copy) into frontend/.next-box
#   4. ops/shinrai-fe-swap.ps1: stop :3137, keep the current build outside the repo, swap, start via the one command,
#      and put the previous build back if the new one does not answer
# Usage:  bash ops/shinrai-fe-build-on-box.sh          (build + swap)
#         bash ops/shinrai-fe-build-on-box.sh --restore (put the previous build back)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BOX="${SHINRAI_MODEL_HOST:-saveenas@192.168.30.206}"
FE="$ROOT/projects/shinrai/frontend"
SWAP="$(cygpath -w "$ROOT/ops/shinrai-fe-swap.ps1" 2>/dev/null || echo "$ROOT/ops/shinrai-fe-swap.ps1")"

if [[ "${1:-}" == "--restore" ]]; then
  exec powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$SWAP" -Restore
fi

echo "[1/4] syncing the code to $BOX"
bash "$ROOT/ops/shinrai-box-tests.sh" sync >/dev/null

echo "[2/4] building on the box"
if ! bash "$ROOT/ops/shinrai-box-tests.sh" run \
    'cd frontend && rm -rf .next && node node_modules/next/dist/bin/next build > next-build.log 2>&1 && test -s .next/BUILD_ID'; then
  echo "[FAIL] the box build failed — last lines:" >&2
  bash "$ROOT/ops/shinrai-box-tests.sh" run 'tail -15 frontend/next-build.log' >&2 || true
  exit 1
fi

echo "[3/4] fetching the build output"
rm -rf "$FE/.next-box"
mkdir -p "$FE/.next-box"
ssh -o BatchMode=yes "$BOX" 'cd ~/temp_data/shinrai-check/projects/shinrai/frontend/.next && tar -czf - --exclude=./cache --exclude=./standalone .' \
  | tar -xzf - -C "$FE/.next-box"
[[ -s "$FE/.next-box/BUILD_ID" ]] || { echo "[FAIL] the fetched build has no BUILD_ID" >&2; exit 1; }
echo "  build $(cat "$FE/.next-box/BUILD_ID"), $(du -sh "$FE/.next-box" | cut -f1)"

echo "[4/4] swapping it in"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$SWAP" | tr -d '\r'
