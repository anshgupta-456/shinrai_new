#!/usr/bin/env bash
# ws-restore-drill.sh — NON-DESTRUCTIVE restic restore drill (survivability invariant §2.10).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Proves a backup is actually restorable: restores ONE small probe file from the
# latest snapshot into a fresh /tmp dir and checksums it against the live original.
# READ-ONLY against the repo — never runs backup/forget/prune, never touches live paths.
#
# Usage (on WS as dev):
#   bash ops/ws-restore-drill.sh             # full drill against the F: repo
#   bash ops/ws-restore-drill.sh --dry-run   # list snapshots only, no restore
#
# Env overrides:
#   RESTIC_REPO          — repo to drill        (default /mnt/f/restic-snapshots-v2;
#                          E: mirror = /mnt/e/shristyverse/backup-repo)
#   RESTIC_PASSWORD_FILE — password file        (default /home/dev/.config/restic/password)
#   PROBE_PATH           — file to restore+diff (default the restic password file —
#                          inside the campus-backup /home/dev/.config path)
#
# Exit: 0 = restored file matches live original (or --dry-run listed snapshots) · 1 = any failure.
set -euo pipefail

REPO="${RESTIC_REPO:-/mnt/f/restic-snapshots-v2}"
PASS="${RESTIC_PASSWORD_FILE:-/home/dev/.config/restic/password}"
PROBE="${PROBE_PATH:-/home/dev/.config/restic/password}"
DRY_RUN=0
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=1

log()  { printf '[restore-drill] %s\n' "$*"; }
die()  { printf '[restore-drill] ❌ %s\n' "$*" >&2; exit 1; }

r() { restic -r "$REPO" --password-file "$PASS" "$@"; }

# ── 1. preflight ─────────────────────────────────────────────────────────────
command -v restic >/dev/null 2>&1 || die "restic not installed"
[[ -r "$PASS" ]]                  || die "password file unreadable: $PASS"
[[ -e "$REPO" ]]                  || die "repo path missing: $REPO"
r cat config >/dev/null 2>&1      || die "repo unreachable or wrong password: $REPO"
log "preflight OK — repo $REPO"

# ── 2. latest snapshot ───────────────────────────────────────────────────────
if [[ "$DRY_RUN" -eq 1 ]]; then
  log "--dry-run: snapshots in $REPO"
  r snapshots
  exit 0
fi

SNAP_ID="$(r snapshots --json latest \
  | python3 -c 'import json,sys; s=json.load(sys.stdin); print(s[-1]["short_id"] if s else "")')"
[[ -n "$SNAP_ID" ]] || die "no snapshots found in $REPO"
log "latest snapshot: $SNAP_ID"

[[ -r "$PROBE" ]] || die "live probe file unreadable (cannot compare): $PROBE"

# ── 3. restore probe into a fresh temp dir (never a live path) ───────────────
TMP="$(mktemp -d /tmp/shinrai-restore-drill-XXXXXX)"
chmod 700 "$TMP"
trap 'rm -rf "$TMP"' EXIT
log "restoring $PROBE → $TMP"
r restore "$SNAP_ID" --target "$TMP" --include "$PROBE" >/dev/null \
  || die "restic restore failed"

# ── 4. verify: exists + checksum matches the live original ───────────────────
RESTORED="$TMP$PROBE"
[[ -f "$RESTORED" ]] || die "restored file missing: $RESTORED (probe not in snapshot $SNAP_ID?)"

LIVE_SUM="$(sha256sum "$PROBE"    | awk '{print $1}')"
REST_SUM="$(sha256sum "$RESTORED" | awk '{print $1}')"
if [[ "$LIVE_SUM" != "$REST_SUM" ]]; then
  die "checksum MISMATCH — live $LIVE_SUM vs restored $REST_SUM (snapshot $SNAP_ID is stale or corrupt)"
fi

# ── 5. clean exit (temp dir removed by trap) ─────────────────────────────────
log "✅ drill PASSED — snapshot $SNAP_ID restores byte-identical ($LIVE_SUM)"
exit 0
