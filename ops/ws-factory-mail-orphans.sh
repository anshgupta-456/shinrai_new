#!/usr/bin/env bash
set -euo pipefail

REPO="${SHINRAI_REPO:-/home/dev/projects/shinrai-ws}"
MAIL_CONTAINER="${FACTORY_MAIL_CONTAINER:-shinrai-factory-mail-intake}"
MAIL_VOLUME="${FACTORY_MAIL_VOLUME:-shinrai-factory-open-design_factory-mail-data}"
STAGE_DIR="${FACTORY_OPEN_DESIGN_BACKUP_DIR:-/home/dev/.shinrai/db-snapshots/factory-open-design}"
BACKUP_SCRIPT="$REPO/ops/ws-factory-open-design-backup.sh"
COMMAND="${1:-inspect}"

log() { printf '[factory-mail-orphans] %s\n' "$*"; }
die() { log "ERROR: $*" >&2; exit 1; }

[[ "$COMMAND" == "inspect" || "$COMMAND" == "reconcile" ]] || \
  die "usage: $0 {inspect|reconcile}"
command -v docker >/dev/null 2>&1 || die "missing command: docker"
docker inspect "$MAIL_CONTAINER" >/dev/null 2>&1 || \
  die "mail container is missing: $MAIL_CONTAINER"
docker volume inspect "$MAIL_VOLUME" >/dev/null 2>&1 || \
  die "mail volume is missing: $MAIL_VOLUME"
[[ -x "$BACKUP_SCRIPT" ]] || die "backup script is unavailable: $BACKUP_SCRIPT"

MAIL_IMAGE="$(docker inspect -f '{{.Config.Image}}' "$MAIL_CONTAINER")"
was_running="$(docker inspect -f '{{.State.Running}}' "$MAIL_CONTAINER")"
backup_permissions_changed=0

cleanup() {
  if [[ "$backup_permissions_changed" -eq 1 ]]; then
    chmod 0600 "$STAGE_DIR/data.tar.gz" "$STAGE_DIR/manifest.txt" 2>/dev/null || true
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
  --network none
  --read-only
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
  [[ -s "$STAGE_DIR/data.tar.gz" && -s "$STAGE_DIR/manifest.txt" ]] || \
    die "verified backup artifacts are missing"
  chmod 0644 "$STAGE_DIR/data.tar.gz" "$STAGE_DIR/manifest.txt"
  backup_permissions_changed=1
  "${docker_run[@]}" \
    --volume "$STAGE_DIR:/backup:ro" \
    --entrypoint python \
    "$MAIL_IMAGE" \
    -B orphan_maintenance.py \
    reconcile \
    --data-dir /data \
    --backup-archive /backup/data.tar.gz \
    --backup-manifest /backup/manifest.txt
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
