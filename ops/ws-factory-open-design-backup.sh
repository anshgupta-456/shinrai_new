#!/usr/bin/env bash
set -euo pipefail

REPO="${SHINRAI_REPO:-/home/dev/projects/shinrai-ws}"
CONTAINER="${FACTORY_OPEN_DESIGN_CONTAINER:-shinrai-factory-open-design}"
VOLUME="${FACTORY_OPEN_DESIGN_VOLUME:-shinrai-factory-open-design_factory-open-design-data}"
MAIL_CONTAINER="${FACTORY_MAIL_CONTAINER:-shinrai-factory-mail-intake}"
MAIL_VOLUME="${FACTORY_MAIL_VOLUME:-shinrai-factory-open-design_factory-mail-data}"
AUTH_CONTAINER="${FACTORY_AUTH_CONTAINER:-shinrai-factory-auth-gateway}"
AUTH_VOLUME="${FACTORY_AUTH_VOLUME:-shinrai-factory-open-design_factory-auth-data}"
GBRAIN_CONTAINER="${FACTORY_GBRAIN_CONTAINER:-shinrai-factory-gbrain}"
GBRAIN_VOLUME="${FACTORY_GBRAIN_VOLUME:-shinrai-factory-open-design_factory-gbrain-data}"
STAGE_DIR="${FACTORY_OPEN_DESIGN_BACKUP_DIR:-/home/dev/.shinrai/db-snapshots/factory-open-design}"
ARCHIVE="$STAGE_DIR/data.tar.gz"
MANIFEST="$STAGE_DIR/manifest.txt"
ORPHAN_TOOL="$REPO/deploy/factory-open-design/mail-intake/orphan_maintenance.py"

log() { printf '[factory-open-design-backup] %s\n' "$*"; }
die() { log "ERROR: $*" >&2; exit 1; }

for command_name in docker tar sqlite3 sha256sum; do
  command -v "$command_name" >/dev/null 2>&1 || die "missing command: $command_name"
done
[[ -f "$ORPHAN_TOOL" ]] || die "missing orphan maintenance utility: $ORPHAN_TOOL"

if ! docker volume inspect "$VOLUME" >/dev/null 2>&1; then
  log "volume does not exist yet; nothing to back up"
  exit 0
fi
docker inspect "$CONTAINER" >/dev/null 2>&1 || \
  die "volume exists but container is missing: $CONTAINER"
mail_exists=0
if docker volume inspect "$MAIL_VOLUME" >/dev/null 2>&1; then
  docker inspect "$MAIL_CONTAINER" >/dev/null 2>&1 || \
    die "mail volume exists but container is missing: $MAIL_CONTAINER"
  mail_exists=1
fi
auth_exists=0
if docker volume inspect "$AUTH_VOLUME" >/dev/null 2>&1; then
  docker inspect "$AUTH_CONTAINER" >/dev/null 2>&1 || \
    die "auth volume exists but container is missing: $AUTH_CONTAINER"
  auth_exists=1
fi
gbrain_exists=0
if docker volume inspect "$GBRAIN_VOLUME" >/dev/null 2>&1; then
  docker inspect "$GBRAIN_CONTAINER" >/dev/null 2>&1 || \
    die "GBrain volume exists but container is missing: $GBRAIN_CONTAINER"
  gbrain_exists=1
fi

install -d -m 0700 "$STAGE_DIR"
work_dir="$(mktemp -d "$STAGE_DIR/.snapshot.XXXXXX")"
paused_containers=()
stopped_containers=()

cleanup() {
  for paused in "${paused_containers[@]}"; do
    docker unpause "$paused" >/dev/null 2>&1 || true
  done
  for stopped in "${stopped_containers[@]}"; do
    docker start "$stopped" >/dev/null 2>&1 || true
  done
  find "$work_dir" -depth -delete 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

pause_if_running() {
  local target="$1"
  local running restarting already_paused
  running="$(docker inspect -f '{{.State.Running}}' "$target" 2>/dev/null || printf 'false')"
  restarting="$(docker inspect -f '{{.State.Restarting}}' "$target" 2>/dev/null || printf 'false')"
  already_paused="$(docker inspect -f '{{.State.Paused}}' "$target" 2>/dev/null || printf 'false')"
  if [[ "$restarting" == "true" ]]; then
    docker stop "$target" >/dev/null
    stopped_containers+=("$target")
  elif [[ "$running" == "true" && "$already_paused" != "true" ]]; then
    docker pause "$target" >/dev/null
    paused_containers+=("$target")
  fi
}

stop_if_running() {
  local target="$1"
  local running
  running="$(docker inspect -f '{{.State.Running}}' "$target" 2>/dev/null || printf 'false')"
  if [[ "$running" == "true" ]]; then
    docker stop "$target" >/dev/null
    stopped_containers+=("$target")
  fi
}

wait_if_running() {
  local target="$1"
  local running health
  running="$(docker inspect -f '{{.State.Running}}' "$target" 2>/dev/null || printf 'false')"
  [[ "$running" == "true" ]] || return 0
  for _ in $(seq 1 12); do
    health="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$target" 2>/dev/null || printf 'missing')"
    [[ "$health" == "healthy" || "$health" == "none" ]] && return 0
    sleep 5
  done
  die "container did not recover after snapshot: $target"
}

pause_if_running "$CONTAINER"
if [[ "$mail_exists" -eq 1 ]]; then
  stop_if_running "$MAIL_CONTAINER"
fi
if [[ "$auth_exists" -eq 1 ]]; then
  pause_if_running "$AUTH_CONTAINER"
fi
if [[ "$gbrain_exists" -eq 1 ]]; then
  pause_if_running "$GBRAIN_CONTAINER"
fi

copy_dir="$work_dir/source"
mkdir -p "$copy_dir/open-design"
docker cp "$CONTAINER:/app/.od/." - | tar --no-same-owner -x -C "$copy_dir/open-design"
chmod -R u+rwX "$copy_dir/open-design"
if [[ "$mail_exists" -eq 1 ]]; then
  mkdir -p "$copy_dir/mail-intake"
  docker cp "$MAIL_CONTAINER:/data/." - | tar --no-same-owner -x -C "$copy_dir/mail-intake"
  chmod -R u+rwX "$copy_dir/mail-intake"
  chmod 0700 "$copy_dir/mail-intake"
fi
if [[ "$auth_exists" -eq 1 ]]; then
  mkdir -p "$copy_dir/auth"
  docker cp "$AUTH_CONTAINER:/data/." - | tar --no-same-owner -x -C "$copy_dir/auth"
  chmod -R u+rwX "$copy_dir/auth"
  chmod 0700 "$copy_dir/auth"
fi
if [[ "$gbrain_exists" -eq 1 ]]; then
  mkdir -p "$copy_dir/gbrain"
  docker cp "$GBRAIN_CONTAINER:/data/gbrain/." - | tar --no-same-owner -x -C "$copy_dir/gbrain"
  chmod -R u+rwX "$copy_dir/gbrain"
  chmod 0700 "$copy_dir/gbrain"
fi

mail_orphan_report_sha256="not_created"
if [[ "$mail_exists" -eq 1 && -f "$copy_dir/mail-intake/mail.sqlite3" ]]; then
  PYTHONDONTWRITEBYTECODE=1 python3 "$ORPHAN_TOOL" inspect \
    --data-dir "$copy_dir/mail-intake" \
    --snapshot-copy > "$copy_dir/mail-orphans.json"
  chmod 0600 "$copy_dir/mail-orphans.json"
  mail_orphan_report_sha256="$(sha256sum "$copy_dir/mail-orphans.json" | awk '{print $1}')"
fi

for paused in "${paused_containers[@]}"; do
  docker unpause "$paused" >/dev/null
done
paused_containers=()
for stopped in "${stopped_containers[@]}"; do
  docker start "$stopped" >/dev/null
done
stopped_containers=()
wait_if_running "$CONTAINER"
if [[ "$mail_exists" -eq 1 ]]; then
  wait_if_running "$MAIL_CONTAINER"
fi
if [[ "$auth_exists" -eq 1 ]]; then
  wait_if_running "$AUTH_CONTAINER"
fi
if [[ "$gbrain_exists" -eq 1 ]]; then
  wait_if_running "$GBRAIN_CONTAINER"
fi

verify_dir="$work_dir/verify"
mkdir -p "$verify_dir"
tar -C "$copy_dir" -czf "$work_dir/data.tar.gz" .
tar -xzf "$work_dir/data.tar.gz" -C "$verify_dir"
[[ -f "$verify_dir/open-design/app.sqlite" ]] || die "snapshot is missing Open Design app.sqlite"

open_design_integrity="$(sqlite3 "$verify_dir/open-design/app.sqlite" 'PRAGMA integrity_check;')"
[[ "$open_design_integrity" == "ok" ]] || die "Open Design SQLite integrity check failed: $open_design_integrity"
mail_integrity="not_created"
if [[ "$mail_exists" -eq 1 ]]; then
  if [[ -f "$verify_dir/mail-intake/mail.sqlite3" ]]; then
    mail_integrity="$(sqlite3 "$verify_dir/mail-intake/mail.sqlite3" 'PRAGMA integrity_check;')"
    [[ "$mail_integrity" == "ok" ]] || die "mail SQLite integrity check failed: $mail_integrity"
  fi
fi
auth_integrity="not_created"
if [[ "$auth_exists" -eq 1 && -f "$verify_dir/auth/factory-auth.sqlite3" ]]; then
  auth_integrity="$(sqlite3 "$verify_dir/auth/factory-auth.sqlite3" 'PRAGMA integrity_check;')"
  [[ "$auth_integrity" == "ok" ]] || die "Factory auth SQLite integrity check failed: $auth_integrity"
fi
gbrain_integrity="not_created"
if [[ "$gbrain_exists" -eq 1 ]]; then
  gbrain_databases="$(find "$verify_dir/gbrain" -type f -name 'ns-*.db' -print)"
  if [[ -n "$gbrain_databases" ]]; then
    while IFS= read -r gbrain_database; do
      [[ "$(sqlite3 "$gbrain_database" 'PRAGMA integrity_check;')" == "ok" ]] || \
        die "Factory GBrain SQLite integrity check failed: $gbrain_database"
    done <<<"$gbrain_databases"
    gbrain_integrity="ok"
  fi
fi

digest="$(sha256sum "$work_dir/data.tar.gz" | awk '{print $1}')"
image="$(docker inspect -f '{{.Config.Image}}' "$CONTAINER" 2>/dev/null || printf 'container-not-created')"
mail_image="$(docker inspect -f '{{.Config.Image}}' "$MAIL_CONTAINER" 2>/dev/null || printf 'container-not-created')"
created_at="$(date -u +'%Y-%m-%dT%H:%M:%SZ')"
cat > "$work_dir/manifest.txt" <<EOF
created_at=$created_at
container=$CONTAINER
image=$image
volume=$VOLUME
mail_container=$MAIL_CONTAINER
mail_image=$mail_image
mail_volume=$MAIL_VOLUME
auth_container=$AUTH_CONTAINER
auth_volume=$AUTH_VOLUME
gbrain_container=$GBRAIN_CONTAINER
gbrain_volume=$GBRAIN_VOLUME
sha256=$digest
open_design_sqlite_integrity=$open_design_integrity
mail_sqlite_integrity=$mail_integrity
auth_sqlite_integrity=$auth_integrity
gbrain_sqlite_integrity=$gbrain_integrity
mail_orphan_report_sha256=$mail_orphan_report_sha256
EOF

mv -f "$work_dir/data.tar.gz" "$ARCHIVE"
mv -f "$work_dir/manifest.txt" "$MANIFEST"
chmod 0600 "$ARCHIVE" "$MANIFEST"
if [[ "$(id -u)" -eq 0 ]] && id dev >/dev/null 2>&1; then
  chown -R dev:dev "$STAGE_DIR"
fi

log "verified snapshot staged at $ARCHIVE"
