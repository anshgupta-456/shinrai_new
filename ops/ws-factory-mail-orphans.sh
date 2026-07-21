#!/usr/bin/env bash
set -euo pipefail

REPO="${SHINRAI_REPO:-/home/dev/projects/shinrai-ws}"
MAIL_CONTAINER="${FACTORY_MAIL_CONTAINER:-shinrai-factory-mail-intake}"
MAIL_VOLUME="${FACTORY_MAIL_VOLUME:-shinrai-factory-open-design_factory-mail-data}"
STAGE_DIR="${FACTORY_OPEN_DESIGN_BACKUP_DIR:-/var/lib/shinrai-backups/factory-open-design}"
BACKUP_SCRIPT="$REPO/ops/ws-factory-open-design-backup.sh"
RESTORE_SCRIPT="$REPO/ops/ws-factory-open-design-restore-drill.sh"
LOCK_DIR=/run/lock/shinrai-factory
LOCK_FILE="$LOCK_DIR/mail-orphans.lock"
COMMAND="${1:-inspect}"

log() { printf '[factory-mail-orphans] %s\n' "$*"; }
die() { log "ERROR: $*" >&2; exit 1; }

[[ "$COMMAND" == "inspect" || "$COMMAND" == "reconcile" ]] || \
  die "usage: $0 {inspect|reconcile}"
if [[ "$(id -u)" -ne 0 ]]; then
  command -v sudo >/dev/null 2>&1 || die "sudo is required for root-only Factory backup custody"
  exec sudo -n env SHINRAI_REPO="$REPO" FACTORY_MAIL_CONTAINER="$MAIL_CONTAINER" \
    FACTORY_MAIL_VOLUME="$MAIL_VOLUME" FACTORY_OPEN_DESIGN_BACKUP_DIR="$STAGE_DIR" "$0" "$COMMAND"
fi
for command_name in docker flock stat; do
  command -v "$command_name" >/dev/null 2>&1 || die "missing command: $command_name"
done
if [[ ! -e "$LOCK_DIR" && ! -L "$LOCK_DIR" ]]; then install -d -o root -g root -m 0700 "$LOCK_DIR"; fi
[[ -d "$LOCK_DIR" && ! -L "$LOCK_DIR" && "$(stat -c '%u:%g:%a' "$LOCK_DIR")" == "0:0:700" ]] || \
  die "mail-maintenance lock directory custody is invalid"
if [[ -e "$LOCK_FILE" || -L "$LOCK_FILE" ]]; then
  [[ -f "$LOCK_FILE" && ! -L "$LOCK_FILE" && "$(stat -c %h "$LOCK_FILE")" == "1" ]] || \
    die "mail-maintenance lock is unsafe"
fi
exec 9>>"$LOCK_FILE"
chown root:root "$LOCK_FILE"
chmod 0600 "$LOCK_FILE"
flock -n 9 || die "another Factory mail maintenance operation is active"
docker inspect "$MAIL_CONTAINER" >/dev/null 2>&1 || \
  die "mail container is missing: $MAIL_CONTAINER"
docker volume inspect "$MAIL_VOLUME" >/dev/null 2>&1 || \
  die "mail volume is missing: $MAIL_VOLUME"
[[ -x "$BACKUP_SCRIPT" ]] || die "backup script is unavailable: $BACKUP_SCRIPT"
[[ -x "$RESTORE_SCRIPT" ]] || die "restore drill is unavailable: $RESTORE_SCRIPT"

MAIL_IMAGE="$(docker inspect -f '{{.Image}}' "$MAIL_CONTAINER")"
[[ "$MAIL_IMAGE" =~ ^sha256:[a-f0-9]{64}$ ]] || die "mail container has no immutable image identity"
was_running="$(docker inspect -f '{{.State.Running}}' "$MAIL_CONTAINER")"
maintenance_dir=""

cleanup() {
  if [[ -n "$maintenance_dir" && -d "$maintenance_dir" ]]; then
    find "$maintenance_dir" -depth -delete 2>/dev/null || true
  fi
  if [[ "$was_running" == "true" ]]; then
    docker start "$MAIL_CONTAINER" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ "$was_running" == "true" ]]; then
  log "stopping $MAIL_CONTAINER for a quiesced offline lease"
  docker stop "$MAIL_CONTAINER" >/dev/null
fi

docker_run=(
  docker run --rm
  --user 1001:1001
  --network none
  --read-only
  --cap-drop ALL
  --security-opt no-new-privileges:true
  --tmpfs /tmp
  --volume "$MAIL_VOLUME:/data"
)

if [[ "$COMMAND" == "inspect" ]]; then
  "${docker_run[@]}" \
    --entrypoint python \
    "$MAIL_IMAGE" \
    -B orphan_maintenance.py inspect --data-dir /data
else
  log "creating a verified backup before reconciliation"
  FACTORY_MAIL_CONTAINER="$MAIL_CONTAINER" \
    FACTORY_MAIL_VOLUME="$MAIL_VOLUME" \
    "$BACKUP_SCRIPT"
  latest="$STAGE_DIR/LATEST"
  [[ -f "$latest" && ! -L "$latest" && "$(stat -c %u "$latest")" == "0" \
     && "$(stat -c %g "$latest")" == "0" && "$(stat -c %a "$latest")" == "400" \
     && "$(stat -c %h "$latest")" == "1" \
     && "$(wc -l <"$latest" | tr -d ' ')" == "1" ]] || die "verified Factory LATEST pointer is unsafe"
  IFS= read -r generation_id <"$latest"
  [[ "$generation_id" =~ ^[0-9]{8}T[0-9]{6}Z-[0-9]+$ ]] || die "verified Factory generation ID is invalid"
  "$RESTORE_SCRIPT" --generation "$generation_id" >/dev/null
  generation="$STAGE_DIR/generations/$generation_id"
  archive="$generation/data.tar.gz"
  manifest="$generation/manifest.txt"
  [[ -f "$archive" && ! -L "$archive" && -f "$manifest" && ! -L "$manifest" ]] || \
    die "verified Factory generation is missing"
  manifest_value() {
    local key="$1" count line
    count="$(grep -Ec "^${key}=" "$manifest" || true)"
    [[ "$count" -eq 1 ]] || die "verified Factory manifest key is invalid: $key"
    line="$(grep -E "^${key}=" "$manifest")"
    printf '%s' "${line#*=}"
  }
  report_digest="$(manifest_value mail_orphan_report_sha256)"
  [[ "$report_digest" =~ ^[a-f0-9]{64}$ && "$(manifest_value mail_sqlite_integrity)" == "ok" ]] || \
    die "verified Factory generation lacks mail orphan evidence"
  maintenance_dir="$(mktemp -d /run/shinrai-factory-mail-maintenance.XXXXXXXX)"
  payload="$maintenance_dir/payload"
  mkdir -m 0700 "$payload"
  tar -xOzf "$archive" ./mail-orphans.json >"$payload/mail-orphans.json" || \
    die "verified Factory generation lacks one mail orphan inventory"
  [[ "$(sha256sum "$payload/mail-orphans.json" | awk '{print $1}')" == "$report_digest" ]] || \
    die "mail orphan inventory does not match the verified Factory manifest"
  lease_archive="$maintenance_dir/mail-recovery-lease.tar.gz"
  lease_manifest="$maintenance_dir/mail-recovery-lease.manifest"
  tar -C "$payload" -czf "$lease_archive" mail-orphans.json
  lease_digest="$(sha256sum "$lease_archive" | awk '{print $1}')"
  {
    printf 'sha256=%s\n' "$lease_digest"
    printf 'mail_sqlite_integrity=ok\n'
    printf 'mail_orphan_report_sha256=%s\n' "$report_digest"
  } >"$lease_manifest"
  chown -R 1001:1001 "$maintenance_dir"
  chmod 0700 "$maintenance_dir" "$payload"
  chmod 0400 "$payload/mail-orphans.json" "$lease_archive" "$lease_manifest"
  "${docker_run[@]}" \
    --volume "$maintenance_dir:/backup:ro" \
    --entrypoint python \
    "$MAIL_IMAGE" \
    -B orphan_maintenance.py \
    reconcile \
    --data-dir /data \
    --backup-archive /backup/mail-recovery-lease.tar.gz \
    --backup-manifest /backup/mail-recovery-lease.manifest
fi

if [[ "$was_running" == "true" ]]; then
  docker start "$MAIL_CONTAINER" >/dev/null
  was_running=false
  for _ in $(seq 1 12); do
    health="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$MAIL_CONTAINER")"
    if [[ "$health" == "healthy" || "$health" == "none" ]]; then
      log "$COMMAND complete; mail intake recovered"
      exit 0
    fi
    sleep 5
  done
  die "mail intake did not recover after offline maintenance"
fi

log "$COMMAND complete; mail intake remains stopped as it was before maintenance"
