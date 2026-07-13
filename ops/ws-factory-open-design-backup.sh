#!/usr/bin/env bash
set -euo pipefail

CONTAINER="${FACTORY_OPEN_DESIGN_CONTAINER:-shinrai-factory-open-design}"
VOLUME="${FACTORY_OPEN_DESIGN_VOLUME:-shinrai-factory-open-design_factory-open-design-data}"
STAGE_DIR="${FACTORY_OPEN_DESIGN_BACKUP_DIR:-/home/dev/.shinrai/db-snapshots/factory-open-design}"
ARCHIVE="$STAGE_DIR/data.tar.gz"
MANIFEST="$STAGE_DIR/manifest.txt"

log() { printf '[factory-open-design-backup] %s\n' "$*"; }
die() { log "ERROR: $*" >&2; exit 1; }

for command_name in docker tar sqlite3 sha256sum; do
  command -v "$command_name" >/dev/null 2>&1 || die "missing command: $command_name"
done

if ! docker volume inspect "$VOLUME" >/dev/null 2>&1; then
  log "volume does not exist yet; nothing to back up"
  exit 0
fi
docker inspect "$CONTAINER" >/dev/null 2>&1 || \
  die "volume exists but container is missing: $CONTAINER"

install -d -m 0700 "$STAGE_DIR"
work_dir="$(mktemp -d "$STAGE_DIR/.snapshot.XXXXXX")"
paused_by_us=0

cleanup() {
  if [[ "$paused_by_us" -eq 1 ]]; then
    docker unpause "$CONTAINER" >/dev/null 2>&1 || true
  fi
  find "$work_dir" -depth -delete 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

running="$(docker inspect -f '{{.State.Running}}' "$CONTAINER" 2>/dev/null || printf 'false')"
already_paused="$(docker inspect -f '{{.State.Paused}}' "$CONTAINER" 2>/dev/null || printf 'false')"
if [[ "$running" == "true" && "$already_paused" != "true" ]]; then
  docker pause "$CONTAINER" >/dev/null
  paused_by_us=1
fi

copy_dir="$work_dir/source"
mkdir -p "$copy_dir"
docker cp "$CONTAINER:/app/.od/." "$copy_dir"

if [[ "$paused_by_us" -eq 1 ]]; then
  docker unpause "$CONTAINER" >/dev/null
  paused_by_us=0
fi

verify_dir="$work_dir/verify"
mkdir -p "$verify_dir"
tar -C "$copy_dir" -czf "$work_dir/data.tar.gz" .
tar -xzf "$work_dir/data.tar.gz" -C "$verify_dir"
[[ -f "$verify_dir/app.sqlite" ]] || die "snapshot is missing app.sqlite"

integrity="$(sqlite3 "$verify_dir/app.sqlite" 'PRAGMA integrity_check;')"
[[ "$integrity" == "ok" ]] || die "SQLite integrity check failed: $integrity"

digest="$(sha256sum "$work_dir/data.tar.gz" | awk '{print $1}')"
image="$(docker inspect -f '{{.Config.Image}}' "$CONTAINER" 2>/dev/null || printf 'container-not-created')"
created_at="$(date -u +'%Y-%m-%dT%H:%M:%SZ')"
cat > "$work_dir/manifest.txt" <<EOF
created_at=$created_at
container=$CONTAINER
image=$image
volume=$VOLUME
sha256=$digest
sqlite_integrity=ok
EOF

mv -f "$work_dir/data.tar.gz" "$ARCHIVE"
mv -f "$work_dir/manifest.txt" "$MANIFEST"
chmod 0600 "$ARCHIVE" "$MANIFEST"
if [[ "$(id -u)" -eq 0 ]] && id dev >/dev/null 2>&1; then
  chown -R dev:dev "$STAGE_DIR"
fi

log "verified snapshot staged at $ARCHIVE"
