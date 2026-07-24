#!/usr/bin/env bash
set -euo pipefail

MODE="${1:-report}"
STATE_ROOT="${SHINRAI_STATE_ROOT:-/home/dev/.shinrai}"
LOCK_FILE="${SHINRAI_DOCKER_MAINTENANCE_LOCK:-$STATE_ROOT/locks/docker-storage-maintenance.lock}"
RECEIPT_ROOT="${SHINRAI_DOCKER_MAINTENANCE_RECEIPTS:-$STATE_ROOT/storage-maintenance}"
ROOT_MOUNT="${SHINRAI_DOCKER_ROOT_MOUNT:-/}"
TRIGGER_PERCENT="${SHINRAI_DOCKER_PRUNE_TRIGGER_PERCENT:-82}"
CRITICAL_PERCENT="${SHINRAI_DOCKER_CRITICAL_PERCENT:-90}"
RETENTION_HOURS="${SHINRAI_DOCKER_BUILD_CACHE_RETENTION_HOURS:-168}"
KEEP_STORAGE_GB="${SHINRAI_DOCKER_BUILD_CACHE_KEEP_GB:-250}"

log() { printf '[shinrai-docker-storage] %s\n' "$*"; }
die() { printf '[shinrai-docker-storage] ERROR: %s\n' "$*" >&2; exit 1; }

require_integer() {
  local name="$1"
  local value="$2"
  local minimum="$3"
  local maximum="$4"
  [[ "$value" =~ ^[0-9]+$ ]] || die "$name must be an integer"
  (( value >= minimum && value <= maximum )) || die "$name is outside its admitted range"
}

case "$MODE" in
  report|apply) ;;
  *) die "usage: $0 [report|apply]" ;;
esac

require_integer "trigger percent" "$TRIGGER_PERCENT" 50 95
require_integer "critical percent" "$CRITICAL_PERCENT" "$TRIGGER_PERCENT" 99
require_integer "retention hours" "$RETENTION_HOURS" 24 8760
require_integer "keep storage GB" "$KEEP_STORAGE_GB" 50 2000

for command_name in docker df flock jq curl sha256sum; do
  command -v "$command_name" >/dev/null || die "$command_name is required"
done

mkdir -p -- "$(dirname "$LOCK_FILE")" "$RECEIPT_ROOT"
exec 9>"$LOCK_FILE"
flock -n 9 || die "another storage-maintenance run holds the lock"

before_snapshot="$(mktemp)"
after_snapshot="$(mktemp)"
prune_output="$(mktemp)"
receipt_tmp="$(mktemp "$RECEIPT_ROOT/.receipt.XXXXXXXXXX")"
cleanup() {
  rm -f -- "$before_snapshot" "$after_snapshot" "$prune_output" "$receipt_tmp"
}
trap cleanup EXIT

snapshot_running_containers() {
  local destination="$1"
  local ids=()
  while IFS= read -r id; do
    [[ -n "$id" ]] && ids+=("$id")
  done < <(docker ps -q | LC_ALL=C sort)
  if (( ${#ids[@]} == 0 )); then
    : >"$destination"
    return
  fi
  docker inspect \
    --format '{{.Id}} {{.Image}} {{.Name}} {{.HostConfig.RestartPolicy.Name}} {{.State.Running}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' \
    "${ids[@]}" | LC_ALL=C sort >"$destination"
}

root_usage_percent() {
  df -P "$ROOT_MOUNT" | awk 'NR==2 {gsub(/%/, "", $5); print $5}'
}

verify_health_endpoints() {
  local endpoint
  for endpoint in \
    "http://127.0.0.1:3210/__candidate/health" \
    "http://127.0.0.1:8003/health" \
    "http://127.0.0.1:8220/health" \
    "http://127.0.0.1:8221/health"; do
    curl -fsS --max-time 15 "$endpoint" >/dev/null \
      || die "required health endpoint failed after maintenance: $endpoint"
  done
}

snapshot_running_containers "$before_snapshot"
before_snapshot_sha="$(sha256sum "$before_snapshot" | awk '{print $1}')"
before_usage="$(root_usage_percent)"
require_integer "root filesystem usage" "$before_usage" 0 100
before_builder_bytes="$(docker system df --format '{{json .}}' 2>/dev/null | jq -s '[.[] | select(.Type == "Build Cache") | (.Reclaimable | capture("(?<n>[0-9.]+)(?<u>[A-Za-z]+)").n | tonumber)] | add // 0' 2>/dev/null || printf '0')"
timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
action="report_only"
after_usage="$before_usage"
after_snapshot_sha="$before_snapshot_sha"

if [[ "$MODE" == "apply" && "$before_usage" -ge "$TRIGGER_PERCENT" ]]; then
  action="build_cache_pruned"
  log "root usage ${before_usage}% reached ${TRIGGER_PERCENT}%; pruning only old BuildKit cache"
  docker builder prune \
    --force \
    --filter "until=${RETENTION_HOURS}h" \
    --keep-storage "${KEEP_STORAGE_GB}GB" >"$prune_output"
  snapshot_running_containers "$after_snapshot"
  cmp -s "$before_snapshot" "$after_snapshot" \
    || die "running container identity, image, restart policy, or health changed during cache maintenance"
  after_snapshot_sha="$(sha256sum "$after_snapshot" | awk '{print $1}')"
  verify_health_endpoints
  after_usage="$(root_usage_percent)"
  require_integer "post-maintenance root filesystem usage" "$after_usage" 0 100
  (( after_usage <= before_usage )) || die "root filesystem usage increased after cache maintenance"
fi

if [[ "$after_usage" -ge "$CRITICAL_PERCENT" ]]; then
  log "root usage remains critical at ${after_usage}%; image deletion requires a separately approved protected-digest plan"
fi

receipt="$RECEIPT_ROOT/receipt-${timestamp}.json"
jq -n \
  --arg schema "shinrai.docker-storage-maintenance.v1" \
  --arg mode "$MODE" \
  --arg action "$action" \
  --arg timestamp "$timestamp" \
  --arg before_snapshot_sha "sha256:$before_snapshot_sha" \
  --arg after_snapshot_sha "sha256:$after_snapshot_sha" \
  --argjson trigger_percent "$TRIGGER_PERCENT" \
  --argjson critical_percent "$CRITICAL_PERCENT" \
  --argjson retention_hours "$RETENTION_HOURS" \
  --argjson keep_storage_gb "$KEEP_STORAGE_GB" \
  --argjson before_usage_percent "$before_usage" \
  --argjson after_usage_percent "$after_usage" \
  --argjson before_builder_reclaimable_units "$before_builder_bytes" \
  '{
    schema: $schema,
    mode: $mode,
    action: $action,
    timestamp: $timestamp,
    policy: {
      trigger_percent: $trigger_percent,
      critical_percent: $critical_percent,
      retention_hours: $retention_hours,
      keep_storage_gb: $keep_storage_gb,
      permitted_deletion_class: "build-cache-only"
    },
    filesystem: {
      before_usage_percent: $before_usage_percent,
      after_usage_percent: $after_usage_percent
    },
    running_container_snapshot: {
      before_sha256: $before_snapshot_sha,
      after_sha256: $after_snapshot_sha,
      unchanged: ($before_snapshot_sha == $after_snapshot_sha)
    },
    before_builder_reclaimable_units: $before_builder_reclaimable_units
  }' >"$receipt_tmp"
chmod 0644 "$receipt_tmp"
mv -- "$receipt_tmp" "$receipt"
log "receipt: $receipt"
cat "$receipt"
