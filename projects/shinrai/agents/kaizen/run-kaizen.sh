#!/usr/bin/env bash
# run-kaizen.sh — one scheduled kaizen pass (offline, PROPOSE-ONLY).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Reads the runtime homes' logs + the Core BE log, asks the on-prem genius what
# to repair, and pushes a `kaizen/<ts>` proposal branch for HUMAN review. It
# never writes to main and never applies anything (see kaizen.py guardrails).
#
# Schedule (P6 deploy, on the WS — crontab of the deploy user):
#   30 4 * * *  bash /path/to/agents/kaizen/run-kaizen.sh
# Until P6 it is run manually after live sessions.
#
# Env: KAIZEN_GENIUS_URL (default http://127.0.0.1:8003/v1)
#      KAIZEN_LOG_DIRS   (colon-separated; default the dev-harness /tmp logs)
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

IFS=':' read -ra DIRS <<< "${KAIZEN_LOG_DIRS:-/tmp/kaizen-evidence}"
ARGS=()
for d in "${DIRS[@]}"; do [ -e "$d" ] && ARGS+=(--logs "$d"); done
[ ${#ARGS[@]} -gt 0 ] || { echo "kaizen: no log sources exist — skipping" >&2; exit 0; }

exec python3 "$HERE/kaizen.py" "${ARGS[@]}"
