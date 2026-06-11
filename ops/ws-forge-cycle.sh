#!/usr/bin/env bash
# ws-forge-cycle.sh — one FORGE self-build cycle: north codes, gates judge, PM merges.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Run ON the WS (WSL user dev):
#   bash ops/ws-forge-cycle.sh                  # next unchecked BACKLOG task
#   bash ops/ws-forge-cycle.sh --dry-run        # ask + validate only
#
# Sequence (the product genius is DOWN only between the two switches):
#   1. restic pre-op snapshot (blast-radius doctrine)
#   2. switch :8003 → north (North-Mini-Code, the coding genius)
#   3. forge.py: model writes the patch in a detached worktree, gates run
#      inside it, self-repair rounds, branch forge/<ts> pushed to Forgejo
#   4. ALWAYS switch :8003 back → genius (trap), product smoke must be green
#
# PROPOSE-ONLY: nothing lands on main here. Review the forge/<ts> branch,
# merge = the approval, then deploy as usual.
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
cd "$REPO"

log() { printf '[ws-forge-cycle] %s\n' "$*"; }

log "pre-op restic snapshot…"
campus-backup.sh >/dev/null 2>&1 || log "WARN: campus-backup failed (continuing — forge is propose-only)"

restore_genius() {
  log "restoring genius on :8003…"
  bash "$REPO/ops/ws-llm-switch.sh" genius
  log "product smoke after restore…"
  bash "$REPO/ops/ws-product-smoke.sh"
}
trap restore_genius EXIT

log "switching :8003 → north (coding genius)…"
bash "$REPO/ops/ws-llm-switch.sh" north

log "running forge…"
rc=0
python3 "$REPO/projects/shinrai/agents/forge/forge.py" "$@" || rc=$?
log "forge exit=$rc (0 = branch ready / clean no-op · 2 = fail-closed)"
exit "$rc"
