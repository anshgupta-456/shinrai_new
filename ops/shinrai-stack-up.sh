#!/usr/bin/env bash
# shinrai-stack-up.sh — thin wrapper; prefer PowerShell on Windows.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
#   bash ops/shinrai-stack-up.sh --up
#   bash ops/shinrai-stack-up.sh --status
#   bash ops/shinrai-stack-up.sh --up --with-qwen
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PS1="$ROOT/ops/shinrai-stack-up.ps1"
ARGS=()
for a in "$@"; do
  case "$a" in
    --up) ARGS+=("-Up") ;;
    --status) ARGS+=("-Status") ;;
    --down-factory) ARGS+=("-DownFactory") ;;
    --with-qwen) ARGS+=("-WithQwen") ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "unknown: $a" >&2; exit 1 ;;
  esac
done
if command -v powershell.exe >/dev/null 2>&1; then
  exec powershell.exe -ExecutionPolicy Bypass -File "$PS1" "${ARGS[@]}"
fi
echo "ERROR: powershell.exe required on this Windows checkout" >&2
exit 1
