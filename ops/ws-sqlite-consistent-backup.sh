#!/usr/bin/env bash
# ws-sqlite-consistent-backup.sh — crash-consistent snapshots of every live SQLite DB
# (P10·F1 — survivability). Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# THE GAP (deep-research-verified 2026-06-15, memory survivability-memory-learning-2026-06-15):
# a naive cp / restic-snapshot of a LIVE SQLite .db in WAL mode is NOT crash-consistent — a COMMIT
# can live only in the -wal file, so snapshotting the .db mid-txn can restore CORRUPT or STALE.
# (Core-BE's shinrai.db routinely carries a multi-MB -wal.) VACUUM-INTO was REFUTED as a fix.
#
# THE FIX: SQLite's ONLINE .backup API reads a transactionally-consistent snapshot (it reads
# THROUGH the WAL to the latest committed state) into a single clean file, WITHOUT touching or
# locking-out the live writer. We stage those clean copies; restic then backs up the staging dir.
# This also CLOSES a second gap: the product DBs (Core-BE + GBrain) live in docker volumes that
# campus-backup never included, so product data was not in the daily restic at all.
#
# Idempotent, fail-soft PER-DB (one corrupt/locked DB never aborts the rest), read-only on sources.
# Run as root (the docker-volume files are root-owned); writes the staging dir owned by dev.
#
# Wiring: campus-backup.sh calls this BEFORE its restic run and includes STAGE_DIR in the backup
# paths (see ops/ws-bootstrap.sh). Run standalone any time: sudo ws-sqlite-consistent-backup.sh
set -uo pipefail

STAGE_DIR="${SHINRAI_DB_STAGE_DIR:-/home/dev/.shinrai/db-snapshots}"
STAGE_OWNER="${SHINRAI_DB_STAGE_OWNER:-dev:dev}"
LOG() { printf '[sqlite-backup] %s\n' "$*"; }

command -v sqlite3 >/dev/null || { LOG "FATAL: sqlite3 not installed"; exit 1; }

mkdir -p "$STAGE_DIR"
ok=0; fail=0; skipped=0

# back_up <source.db> <dest-name> — online .backup + integrity-verify the staged copy.
back_up() {
    local src="$1" name="$2" dest="$STAGE_DIR/$2"
    [ -f "$src" ] || { LOG "skip (absent): $src"; skipped=$((skipped+1)); return; }
    # .backup to a temp, verify, then atomically swap — never leave a half-written snapshot in place.
    local tmp="${dest}.tmp"
    rm -f "$tmp"
    if ! sqlite3 "$src" ".backup '$tmp'" 2>/dev/null; then
        LOG "FAIL backup: $src"; rm -f "$tmp"; fail=$((fail+1)); return
    fi
    local integ; integ="$(sqlite3 "$tmp" 'PRAGMA integrity_check;' 2>/dev/null | head -1)"
    if [ "$integ" != "ok" ]; then
        LOG "FAIL integrity ($integ): $src"; rm -f "$tmp"; fail=$((fail+1)); return
    fi
    mv -f "$tmp" "$dest"
    LOG "ok: $name ($(du -h "$dest" | cut -f1), integrity=ok)"
    ok=$((ok+1))
}

# discover a docker volume's host mountpoint (empty if the volume/docker is absent)
vol_mount() { docker volume inspect "$1" --format '{{.Mountpoint}}' 2>/dev/null || true; }

LOG "staging dir: $STAGE_DIR"

# 1. Core-BE — the moat/chat/approvals/runs DB (was NOT in any backup).
BE_VOL="$(vol_mount shinrai-product_be-data)"
[ -n "$BE_VOL" ] && back_up "$BE_VOL/shinrai.db" "core-be__shinrai.db"

# 2. GBrain — one DB per (tenant × product); the on-prem knowledge base (was NOT in any backup).
# The volume mounts AT the container's /data/gbrain, so the ns-*.db sit directly in the mountpoint
# (verified: Destination=/data/gbrain → host _data/ns-*.db, no extra subdir).
GB_VOL="$(vol_mount shinrai-product_gbrain-data)"
if [ -n "$GB_VOL" ]; then
    mkdir -p "$STAGE_DIR/gbrain"
    shopt -s nullglob
    for db in "$GB_VOL"/ns-*.db; do
        back_up "$db" "gbrain/$(basename "$db")"
    done
    shopt -u nullglob
fi

# 3. Forgejo — the on-prem git mirror's DB (was backed up NON-crash-consistently via /var/lib/forgejo).
back_up "/var/lib/forgejo/data/forgejo.db" "forgejo__forgejo.db"

# staging dir owned by the restic user so campus-backup (runs as dev) can read it.
chown -R "$STAGE_OWNER" "$STAGE_DIR" 2>/dev/null || true
# record provenance for restore drills.
printf 'snapshot_utc=%s\nok=%s fail=%s skipped=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$ok" "$fail" "$skipped" > "$STAGE_DIR/MANIFEST.txt"
chown "$STAGE_OWNER" "$STAGE_DIR/MANIFEST.txt" 2>/dev/null || true

LOG "done: $ok ok, $fail failed, $skipped skipped"
# fail-soft for the daily timer: a DB failure must NOT abort the surrounding restic backup, but a
# TOTAL failure (nothing staged) is worth a non-zero exit for the operator.
[ "$ok" -gt 0 ] || { LOG "WARNING: zero DBs staged"; exit 2; }
exit 0
