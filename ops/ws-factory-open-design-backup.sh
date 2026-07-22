#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

REPO="${SHINRAI_REPO:-/home/dev/projects/shinrai-ws}"
CONTAINER="${FACTORY_OPEN_DESIGN_CONTAINER:-shinrai-factory-open-design}"
VOLUME="${FACTORY_OPEN_DESIGN_VOLUME:-shinrai-factory-open-design_factory-open-design-data}"
MAIL_CONTAINER="${FACTORY_MAIL_CONTAINER:-shinrai-factory-mail-intake}"
MAIL_VOLUME="${FACTORY_MAIL_VOLUME:-shinrai-factory-open-design_factory-mail-data}"
AUTH_CONTAINER="${FACTORY_AUTH_CONTAINER:-shinrai-factory-auth-gateway}"
AUTH_VOLUME="${FACTORY_AUTH_VOLUME:-shinrai-factory-open-design_factory-auth-data}"
GBRAIN_CONTAINER="${FACTORY_GBRAIN_CONTAINER:-shinrai-factory-gbrain}"
GBRAIN_VOLUME="${FACTORY_GBRAIN_VOLUME:-shinrai-factory-open-design_factory-gbrain-data}"
STAGE_DIR="${FACTORY_OPEN_DESIGN_BACKUP_DIR:-/var/lib/shinrai-backups/factory-open-design}"
GENERATIONS_DIR="$STAGE_DIR/generations"
LOCK_FILE="$STAGE_DIR/backup.lock"
ENV_FILE="${FACTORY_OPEN_DESIGN_ENV:-/home/dev/.shinrai/factory-open-design.env}"
KEY_PATH="/var/lib/shinrai/secrets/factory/cad-artifact-hmac-key"
KEY_TOOL="$REPO/ops/ws-factory-cad-artifact-key.sh"
CAD_VERIFIER="$REPO/ops/lib/verify-factory-cad-backup.mjs"
ORPHAN_TOOL="$REPO/deploy/factory-open-design/mail-intake/orphan_maintenance.py"
TEST_MODE="${SHINRAI_FACTORY_BACKUP_TEST_MODE:-0}"
ACTIVE_RUN_DRAIN_SECONDS="${SHINRAI_FACTORY_BACKUP_ACTIVE_RUN_DRAIN_SECONDS:-1800}"
ACTIVE_RUN_POLL_SECONDS="${SHINRAI_FACTORY_BACKUP_ACTIVE_RUN_POLL_SECONDS:-10}"

log() { printf '[factory-open-design-backup] %s\n' "$*"; }
die() { log "ERROR: $*" >&2; exit 1; }

if [[ "$TEST_MODE" != "1" && "$(id -u)" -ne 0 ]]; then
  command -v sudo >/dev/null 2>&1 || die "sudo is required for root-only Factory recovery custody"
  exec sudo -n env \
    SHINRAI_REPO="$REPO" \
    FACTORY_OPEN_DESIGN_CONTAINER="$CONTAINER" FACTORY_OPEN_DESIGN_VOLUME="$VOLUME" \
    FACTORY_MAIL_CONTAINER="$MAIL_CONTAINER" FACTORY_MAIL_VOLUME="$MAIL_VOLUME" \
    FACTORY_AUTH_CONTAINER="$AUTH_CONTAINER" FACTORY_AUTH_VOLUME="$AUTH_VOLUME" \
    FACTORY_GBRAIN_CONTAINER="$GBRAIN_CONTAINER" FACTORY_GBRAIN_VOLUME="$GBRAIN_VOLUME" \
    FACTORY_OPEN_DESIGN_BACKUP_DIR="$STAGE_DIR" \
    FACTORY_OPEN_DESIGN_ENV="$ENV_FILE" \
    SHINRAI_FACTORY_BACKUP_ACTIVE_RUN_DRAIN_SECONDS="$ACTIVE_RUN_DRAIN_SECONDS" \
    SHINRAI_FACTORY_BACKUP_ACTIVE_RUN_POLL_SECONDS="$ACTIVE_RUN_POLL_SECONDS" \
    "$0" "$@"
fi

for command_name in docker tar sqlite3 sha256sum node find stat flock realpath sync; do
  command -v "$command_name" >/dev/null 2>&1 || die "missing command: $command_name"
done
[[ "$#" -eq 0 ]] || die "usage: $0"
[[ "$ACTIVE_RUN_DRAIN_SECONDS" =~ ^[1-9][0-9]*$ ]] || \
  die "active-run drain window must be a positive integer"
[[ "$ACTIVE_RUN_POLL_SECONDS" =~ ^[1-9][0-9]*$ ]] || \
  die "active-run poll interval must be a positive integer"
[[ "$ACTIVE_RUN_POLL_SECONDS" -le "$ACTIVE_RUN_DRAIN_SECONDS" ]] || \
  die "active-run poll interval cannot exceed the drain window"
[[ -f "$ORPHAN_TOOL" && ! -L "$ORPHAN_TOOL" ]] || die "missing or unsafe orphan maintenance utility"
[[ -f "$CAD_VERIFIER" && ! -L "$CAD_VERIFIER" ]] || die "missing or unsafe CAD recovery verifier"

volume_inventory="$(docker volume ls --format '{{.Name}}')" || \
  die "cannot enumerate the standalone Factory recovery boundary"
protected_volumes=("$VOLUME" "$MAIL_VOLUME" "$AUTH_VOLUME" "$GBRAIN_VOLUME")
protected_containers=("$CONTAINER" "$MAIL_CONTAINER" "$AUTH_CONTAINER" "$GBRAIN_CONTAINER")
present_volume_count=0
for protected_volume in "${protected_volumes[@]}"; do
  grep -Fxq "$protected_volume" <<<"$volume_inventory" && present_volume_count=$((present_volume_count + 1))
done
if [[ "$present_volume_count" -eq 0 ]]; then
  log "standalone Factory boundary is absent; nothing to back up"
  exit 0
fi
[[ "$present_volume_count" -eq "${#protected_volumes[@]}" ]] || \
  die "standalone Factory recovery boundary is partial: found $present_volume_count of ${#protected_volumes[@]} exact volumes"
for protected_container in "${protected_containers[@]}"; do
  docker inspect "$protected_container" >/dev/null 2>&1 || \
    die "complete Factory volume boundary has a missing container: $protected_container"
done

if [[ "$TEST_MODE" == "1" ]]; then
  KEY_PATH="${FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE:?test authority path is required}"
  case "$KEY_PATH" in /tmp/*|/private/tmp/*) ;; *) die "test authority must remain under a temporary root" ;; esac
else
  [[ "$STAGE_DIR" == "/var/lib/shinrai-backups/factory-open-design" ]] || \
    die "production Factory backup stage must use its canonical root-owned path"
  [[ -x "$KEY_TOOL" && ! -L "$KEY_TOOL" ]] || die "Factory CAD authority verifier is missing or unsafe"
  "$KEY_TOOL" verify >/dev/null
fi

env_file_value_exact() {
  local key="$1" source="${2:-$ENV_FILE}" count line value
  count="$(grep -Ec "^${key}=" "$source" || true)"
  [[ "$count" -eq 1 ]] || die "$key must occur exactly once in the Factory environment"
  line="$(grep -E "^${key}=" "$source")"
  value="${line#*=}"
  [[ "$value" == /* && "$value" != *$'\n'* && "$value" != *$'\r'* ]] || \
    die "$key must be one safe absolute path"
  case "$value" in *'/../'*|*/..|*'/./'*|*/.|*'//'*) die "$key contains an unsafe path" ;; esac
  printf '%s' "$value"
}

key_metadata="$(stat -c '%u|%g|%a|%s|%h' -- "$KEY_PATH")" || die "CAD authority metadata is unreadable"
IFS='|' read -r key_uid key_gid key_mode key_size key_links <<<"$key_metadata"
expected_authority_uid=0
expected_authority_gid=0
environment_uid="$(id -u dev 2>/dev/null || printf '1000')"
environment_gid="$(id -g dev 2>/dev/null || printf '1000')"
open_design_uid=1001
open_design_gid=1001
mail_uid=1001
mail_gid=1001
auth_uid=1001
auth_gid=1001
gbrain_uid=10001
gbrain_gid=10001
if [[ "$TEST_MODE" == "1" ]]; then
  expected_authority_uid="$(id -u)"
  expected_authority_gid="$key_gid"
  open_design_uid="$expected_authority_uid"
  open_design_gid="$expected_authority_gid"
  mail_uid="$expected_authority_uid"
  mail_gid="$expected_authority_gid"
  auth_uid="$expected_authority_uid"
  auth_gid="$expected_authority_gid"
  gbrain_uid="$expected_authority_uid"
  gbrain_gid="$expected_authority_gid"
  environment_uid="$expected_authority_uid"
  environment_gid="$expected_authority_gid"
fi
[[ "$key_uid" == "$expected_authority_uid" && "$key_gid" == "$expected_authority_gid" \
   && "$key_mode" == "400" && "$key_size" == "32" && "$key_links" == "1" \
   && -f "$KEY_PATH" && ! -L "$KEY_PATH" ]] || \
  die "CAD authority must be root:root mode 0400, exactly 32 bytes, with one hard link"

[[ -f "$ENV_FILE" && ! -L "$ENV_FILE" ]] || die "Factory environment is missing or unsafe"
environment_real="$(realpath "$ENV_FILE")"
if [[ "$TEST_MODE" == "1" ]]; then
  case "$environment_real" in /tmp/*|/private/tmp/*) ;; *) die "test Factory environment must remain temporary" ;; esac
else
  case "$environment_real" in /home/dev/.shinrai/*) ;; *) die "Factory environment is outside approved operator custody" ;; esac
fi
environment_metadata="$(stat -c '%u|%g|%a|%s|%h' -- "$environment_real")"
IFS='|' read -r actual_env_uid actual_env_gid actual_env_mode environment_bytes environment_links <<<"$environment_metadata"
[[ "$actual_env_uid" == "$environment_uid" && "$actual_env_gid" == "$environment_gid" \
   && "$actual_env_mode" == "600" && "$environment_bytes" -gt 0 && "$environment_bytes" -le 65536 \
   && "$environment_links" == "1" ]] || die "Factory environment custody is invalid"
[[ "$(env_file_value_exact FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE "$environment_real")" == "$KEY_PATH" ]] || \
  die "Factory environment must bind the exact CAD artifact-integrity authority path"

auth_secrets_dir="$(env_file_value_exact FACTORY_AUTH_SECRETS_DIR)"
[[ -d "$auth_secrets_dir" && ! -L "$auth_secrets_dir" ]] || die "Factory auth-secret directory is missing or unsafe"
auth_secrets_dir="$(realpath "$auth_secrets_dir")"
if [[ "$TEST_MODE" == "1" ]]; then
  case "$auth_secrets_dir" in /tmp/*|/private/tmp/*) ;; *) die "test Factory auth-secret directory must remain temporary" ;; esac
else
  case "$auth_secrets_dir" in /home/dev/.shinrai/*) ;; *) die "Factory auth-secret directory is outside approved custody" ;; esac
fi
auth_dir_metadata="$(stat -c '%u|%g|%a' -- "$auth_secrets_dir")"
IFS='|' read -r auth_dir_uid auth_dir_gid auth_dir_mode <<<"$auth_dir_metadata"
[[ "$auth_dir_uid" == "$auth_uid" && "$auth_dir_gid" == "$auth_gid" && "$auth_dir_mode" == "700" ]] || \
  die "Factory auth-secret directory must be service-owned mode 0700"
auth_secret_names=(operator-password session-signing-key cad-approval-signing-key platform-cad-bridge-token)
declare -a auth_secret_bytes=()
declare -a auth_secret_hashes=()
for secret_name in "${auth_secret_names[@]}"; do
  secret_path="$auth_secrets_dir/$secret_name"
  [[ -f "$secret_path" && ! -L "$secret_path" ]] || die "Factory auth secret is missing or unsafe: $secret_name"
  secret_metadata="$(stat -c '%u|%g|%a|%s|%h' -- "$secret_path")"
  IFS='|' read -r secret_uid secret_gid secret_mode secret_bytes secret_links <<<"$secret_metadata"
  [[ "$secret_uid" == "$auth_uid" && "$secret_gid" == "$auth_gid" && "$secret_mode" == "600" \
     && "$secret_bytes" -gt 0 && "$secret_bytes" -le 65536 && "$secret_links" == "1" ]] || \
    die "Factory auth secret custody is invalid: $secret_name"
  auth_secret_bytes+=("$secret_bytes")
  auth_secret_hashes+=("$(sha256sum "$secret_path" | awk '{print $1}')")
done
environment_hash="$(sha256sum "$environment_real" | awk '{print $1}')"

mail_exists=1
auth_exists=1
gbrain_exists=1

if [[ -e "$STAGE_DIR" || -L "$STAGE_DIR" ]]; then
  [[ -d "$STAGE_DIR" && ! -L "$STAGE_DIR" ]] || die "backup stage must be a non-symlink directory"
  [[ "$(stat -c %u "$STAGE_DIR")" == "$expected_authority_uid" \
     && "$(stat -c %g "$STAGE_DIR")" == "$expected_authority_gid" \
     && "$(stat -c %a "$STAGE_DIR")" == "700" ]] || die "backup stage custody is invalid"
else
  install -d -m 0700 "$STAGE_DIR"
fi
if [[ -e "$GENERATIONS_DIR" || -L "$GENERATIONS_DIR" ]]; then
  [[ -d "$GENERATIONS_DIR" && ! -L "$GENERATIONS_DIR" \
     && "$(stat -c %u "$GENERATIONS_DIR")" == "$expected_authority_uid" \
     && "$(stat -c %g "$GENERATIONS_DIR")" == "$expected_authority_gid" \
     && "$(stat -c %a "$GENERATIONS_DIR")" == "700" ]] || die "Factory generation-root custody is invalid"
else
  install -d -m 0700 "$GENERATIONS_DIR"
fi
if [[ -e "$LOCK_FILE" || -L "$LOCK_FILE" ]]; then
  [[ -f "$LOCK_FILE" && ! -L "$LOCK_FILE" ]] || die "Factory backup lock is unsafe"
else
  : >"$LOCK_FILE"
fi
chmod 0600 "$LOCK_FILE"
exec 9>>"$LOCK_FILE"
flock -n 9 || die "another Factory backup is already running"

active_factory_run_count() {
  local running
  running="$(docker inspect -f '{{.State.Running}}' "$CONTAINER" 2>/dev/null || printf 'false')"
  if [[ "$running" != "true" ]]; then
    printf '0'
    return 0
  fi
  docker exec --user 1001:1001 "$CONTAINER" node -e '
    const token = String(process.env.OD_API_TOKEN || "").trim();
    if (!token) process.exit(2);
    fetch("http://127.0.0.1:7456/api/runs?status=active", {
      headers: { authorization: `Bearer ${token}` },
    }).then(async (response) => {
      if (!response.ok) process.exit(3);
      const payload = await response.json();
      if (!payload || !Array.isArray(payload.runs)) process.exit(4);
      process.stdout.write(String(payload.runs.length));
    }).catch(() => process.exit(5));
  '
}

wait_for_active_factory_runs() {
  local active elapsed=0 sleep_for
  while true; do
    if ! active="$(active_factory_run_count)"; then
      die "cannot verify the active Factory run boundary; refusing to stop the service"
    fi
    [[ "$active" =~ ^[0-9]+$ ]] || \
      die "active Factory run boundary returned an invalid count"
    if [[ "$active" -eq 0 ]]; then
      [[ "$elapsed" -eq 0 ]] || log "active Factory runs drained after ${elapsed}s; continuing consistent backup"
      return 0
    fi
    if [[ "$elapsed" -ge "$ACTIVE_RUN_DRAIN_SECONDS" ]]; then
      die "active Factory runs did not drain within ${ACTIVE_RUN_DRAIN_SECONDS}s; refusing to interrupt them"
    fi
    if [[ "$elapsed" -eq 0 || $((elapsed % 60)) -eq 0 ]]; then
      log "waiting for $active active Factory run(s) before consistent backup (${elapsed}s elapsed)"
    fi
    sleep_for="$ACTIVE_RUN_POLL_SECONDS"
    if [[ $((elapsed + sleep_for)) -gt "$ACTIVE_RUN_DRAIN_SECONDS" ]]; then
      sleep_for=$((ACTIVE_RUN_DRAIN_SECONDS - elapsed))
    fi
    sleep "$sleep_for"
    elapsed=$((elapsed + sleep_for))
  done
}

# The data volume contains live SQLite state. A consistent snapshot still
# requires a short service stop, but user work owns priority: wait for every
# admitted agent run to become terminal, or fail the backup without signalling
# the application. The next timer/deploy attempt can safely retry.
wait_for_active_factory_runs

work_dir="$(mktemp -d "$STAGE_DIR/.snapshot.XXXXXX")"
generation_work=""
published=0
paused_containers=()
stopped_containers=()

cleanup() {
  local status=$?
  for paused in "${paused_containers[@]}"; do docker unpause "$paused" >/dev/null 2>&1 || true; done
  for stopped in "${stopped_containers[@]}"; do docker start "$stopped" >/dev/null 2>&1 || true; done
  find "$work_dir" -depth -delete 2>/dev/null || true
  if [[ "$published" -ne 1 && -n "$generation_work" && -d "$generation_work" ]]; then
    find "$generation_work" -depth -delete 2>/dev/null || true
  fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

pause_if_running() {
  local target="$1" running restarting already_paused
  running="$(docker inspect -f '{{.State.Running}}' "$target" 2>/dev/null || printf 'false')"
  restarting="$(docker inspect -f '{{.State.Restarting}}' "$target" 2>/dev/null || printf 'false')"
  already_paused="$(docker inspect -f '{{.State.Paused}}' "$target" 2>/dev/null || printf 'false')"
  if [[ "$restarting" == "true" ]]; then docker stop "$target" >/dev/null; stopped_containers+=("$target")
  elif [[ "$running" == "true" && "$already_paused" != "true" ]]; then docker pause "$target" >/dev/null; paused_containers+=("$target")
  fi
}

stop_if_running() {
  local target="$1" running
  running="$(docker inspect -f '{{.State.Running}}' "$target" 2>/dev/null || printf 'false')"
  if [[ "$running" == "true" ]]; then docker stop "$target" >/dev/null; stopped_containers+=("$target"); fi
}

wait_if_running() {
  local target="$1" running health
  running="$(docker inspect -f '{{.State.Running}}' "$target" 2>/dev/null || printf 'false')"
  [[ "$running" == "true" ]] || return 0
  for _ in $(seq 1 12); do
    health="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$target" 2>/dev/null || printf 'missing')"
    [[ "$health" == "healthy" || "$health" == "none" ]] && return 0
    sleep 5
  done
  die "container did not recover after snapshot: $target"
}

tree_hash() {
  tar --sort=name --mtime='UTC 1970-01-01' --numeric-owner -C "$1" -cf - . | sha256sum | awk '{print $1}'
}

mail_snapshot_image=""
if [[ "$mail_exists" -eq 1 ]]; then
  mail_snapshot_image="$(docker inspect -f '{{.Image}}' "$MAIL_CONTAINER")"
  [[ "$mail_snapshot_image" =~ ^sha256:[a-f0-9]{64}$ ]] || \
    die "mail container has no immutable image identity for snapshot inspection"
fi

stop_if_running "$CONTAINER"
[[ "$mail_exists" -eq 0 ]] || stop_if_running "$MAIL_CONTAINER"
[[ "$auth_exists" -eq 0 ]] || pause_if_running "$AUTH_CONTAINER"
[[ "$gbrain_exists" -eq 0 ]] || pause_if_running "$GBRAIN_CONTAINER"

copy_dir="$work_dir/source"
mkdir -p "$copy_dir/open-design" "$copy_dir/authority" "$copy_dir/protected/factory-environment"
install -d -o "$auth_uid" -g "$auth_gid" -m 0700 "$copy_dir/protected/factory-auth-secrets"
cad_before="$work_dir/cad-before"
cad_after="$work_dir/cad-after"
mkdir -p "$cad_before" "$cad_after"
cad_store_live=0
if docker cp "$CONTAINER:/app/.od/factory-cad-artifacts/." - 2>/dev/null | tar -xp -C "$cad_before"; then
  cad_store_live=1
fi
docker cp "$CONTAINER:/app/.od/." - | tar -xp -C "$copy_dir/open-design"
chown "$open_design_uid:$open_design_gid" "$copy_dir/open-design"
legacy_review_backup_root="$copy_dir/open-design/review-repair-backups"
if [[ -e "$legacy_review_backup_root" || -L "$legacy_review_backup_root" ]]; then
  [[ -d "$legacy_review_backup_root" && ! -L "$legacy_review_backup_root" ]] || \
    die "legacy review-backup root is not a safe directory"
  unsafe_legacy_review_entry="$(find "$legacy_review_backup_root" -xdev \( -type d -o -type f \) \
    \( ! -uid "$open_design_uid" -o ! -gid "$open_design_gid" \) \
    ! \( -type d -uid 0 -gid 0 -perm 0755 \) -print -quit)"
  [[ -z "$unsafe_legacy_review_entry" ]] || \
    die "legacy review-backup tree contains unsupported custody drift"
  while IFS= read -r -d '' legacy_review_directory; do
    chown "$open_design_uid:$open_design_gid" "$legacy_review_directory"
    chmod 0700 "$legacy_review_directory"
  done < <(find "$legacy_review_backup_root" -xdev -type d -uid 0 -gid 0 -perm 0755 -print0)
fi
cad_store="$copy_dir/open-design/factory-cad-artifacts"
if [[ "$cad_store_live" -eq 1 ]]; then
  [[ -d "$cad_store" && ! -L "$cad_store" ]] || die "snapshot lost the signed Factory CAD artifact store"
  docker cp "$CONTAINER:/app/.od/factory-cad-artifacts/." - | tar -xp -C "$cad_after"
  chown --reference="$cad_store" "$cad_before" "$cad_after"
  chmod --reference="$cad_store" "$cad_before" "$cad_after"
  cad_hash_before="$(tree_hash "$cad_before")"
  cad_hash_snapshot="$(tree_hash "$cad_store")"
  cad_hash_after="$(tree_hash "$cad_after")"
  [[ "$cad_hash_before" == "$cad_hash_snapshot" && "$cad_hash_before" == "$cad_hash_after" ]] || \
    die "Factory CAD artifact store changed during read-only snapshot capture"
else
  [[ ! -e "$cad_store" && ! -L "$cad_store" ]] || die "CAD store presence changed during snapshot capture"
  install -d -o "$open_design_uid" -g "$open_design_gid" -m 0700 "$cad_store"
fi

install -m 0400 "$KEY_PATH" "$copy_dir/authority/cad-artifact-hmac-key"
cp --no-dereference --preserve=mode,ownership,timestamps -- \
  "$environment_real" "$copy_dir/protected/factory-environment/value"
for index in "${!auth_secret_names[@]}"; do
  secret_name="${auth_secret_names[$index]}"
  cp --no-dereference --preserve=mode,ownership,timestamps -- \
    "$auth_secrets_dir/$secret_name" "$copy_dir/protected/factory-auth-secrets/$secret_name"
done
[[ "$(env_file_value_exact FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE "$copy_dir/protected/factory-environment/value")" == "$KEY_PATH" ]] || \
  die "captured Factory environment drifted from the exact CAD artifact-integrity authority path"
if [[ "$mail_exists" -eq 1 ]]; then
  mkdir -p "$copy_dir/mail-intake"
  docker cp "$MAIL_CONTAINER:/data/." - | tar -xp -C "$copy_dir/mail-intake"
  chown "$mail_uid:$mail_gid" "$copy_dir/mail-intake"
fi
if [[ "$auth_exists" -eq 1 ]]; then
  mkdir -p "$copy_dir/auth"
  docker cp "$AUTH_CONTAINER:/data/." - | tar -xp -C "$copy_dir/auth"
  chown "$auth_uid:$auth_gid" "$copy_dir/auth"
fi
if [[ "$gbrain_exists" -eq 1 ]]; then
  mkdir -p "$copy_dir/gbrain"
  docker cp "$GBRAIN_CONTAINER:/data/gbrain/." - | tar -xp -C "$copy_dir/gbrain"
  chown "$gbrain_uid:$gbrain_gid" "$copy_dir/gbrain"
fi

cad_authentication="$(node "$CAD_VERIFIER" "$cad_store" "$copy_dir/authority/cad-artifact-hmac-key")" || \
  die "signed Factory CAD artifacts do not authenticate with the captured authority"
IFS='|' read -r cad_projects cad_generations cad_bytes <<<"$cad_authentication"
[[ "$cad_projects" =~ ^[0-9]+$ && "$cad_generations" =~ ^[0-9]+$ && "$cad_bytes" =~ ^[0-9]+$ ]] || \
  die "CAD recovery verifier returned an invalid inventory"

mail_orphan_report_sha256="not_created"
if [[ "$mail_exists" -eq 1 && -f "$copy_dir/mail-intake/mail.sqlite3" ]]; then
  docker run --rm \
    --user "$mail_uid:$mail_gid" \
    --network none \
    --read-only \
    --cap-drop ALL \
    --security-opt no-new-privileges:true \
    --tmpfs /tmp \
    --volume "$copy_dir/mail-intake:/data" \
    --entrypoint python \
    "$mail_snapshot_image" \
    -B orphan_maintenance.py inspect --data-dir /data --snapshot-copy > "$copy_dir/mail-orphans.json"
  chmod 0600 "$copy_dir/mail-orphans.json"
  mail_orphan_report_sha256="$(sha256sum "$copy_dir/mail-orphans.json" | awk '{print $1}')"
fi

for paused in "${paused_containers[@]}"; do docker unpause "$paused" >/dev/null; done
paused_containers=()
for stopped in "${stopped_containers[@]}"; do docker start "$stopped" >/dev/null; done
stopped_containers=()
wait_if_running "$CONTAINER"
[[ "$mail_exists" -eq 0 ]] || wait_if_running "$MAIL_CONTAINER"
[[ "$auth_exists" -eq 0 ]] || wait_if_running "$AUTH_CONTAINER"
[[ "$gbrain_exists" -eq 0 ]] || wait_if_running "$GBRAIN_CONTAINER"

verify_dir="$work_dir/verify"
mkdir -p "$verify_dir"
unsafe="$(find "$copy_dir" \( -type b -o -type c -o -type p -o -type s -o -type l \) -print -quit)"
[[ -z "$unsafe" ]] || die "snapshot contains a link or special file"
unsafe="$(find "$copy_dir" -type f -links +1 -print -quit)"
[[ -z "$unsafe" ]] || die "snapshot contains a multiply linked file"
while IFS= read -r -d '' captured_path; do
  [[ "$captured_path" != *$'\n'* && "$captured_path" != *$'\r'* ]] || \
    die "snapshot contains a path that cannot be represented safely"
done < <(find "$copy_dir" -print0)
tar --numeric-owner -C "$copy_dir" -czf "$work_dir/data.tar.gz" .
while IFS= read -r listing; do case "${listing:0:1}" in -|d) ;; *) die "snapshot archive contains a link or special file" ;; esac; done < <(tar -tvzf "$work_dir/data.tar.gz")
tar --same-owner --same-permissions -xpzf "$work_dir/data.tar.gz" -C "$verify_dir"
[[ -f "$verify_dir/open-design/app.sqlite" ]] || die "snapshot is missing Open Design app.sqlite"

restored_key="$verify_dir/authority/cad-artifact-hmac-key"
restored_key_metadata="$(stat -c '%u|%g|%a|%s|%h' "$restored_key")"
[[ "$restored_key_metadata" == "$expected_authority_uid|$expected_authority_gid|400|32|1" ]] || \
  die "restored CAD authority metadata is invalid"
restored_cad_authentication="$(node "$CAD_VERIFIER" "$verify_dir/open-design/factory-cad-artifacts" "$restored_key")" || \
  die "restored client cannot authenticate signed Factory CAD artifacts"
[[ "$restored_cad_authentication" == "$cad_authentication" ]] || die "restored CAD inventory differs from captured inventory"

assert_service_tree_writable() {
  local role="$1" tree="$2" service_uid="$3" service_gid="$4" mode readonly_file relative_path
  [[ -d "$tree" && ! -L "$tree" ]] || die "restored $role tree is missing or unsafe"
  [[ "$(stat -c %u "$tree")" == "$service_uid" && "$(stat -c %g "$tree")" == "$service_gid" ]] || \
    die "restored $role tree is outside its service ownership"
  mode="$(stat -c %a "$tree")"
  [[ $((8#$mode & 8#700)) -eq 8#700 ]] || die "restored $role tree is not writable and traversable by its service"
  [[ -z "$(find "$tree" -xdev \( -type d -o -type f \) ! -uid "$service_uid" -print -quit)" ]] || \
    die "restored $role tree contains an entry outside service uid custody"
  [[ -z "$(find "$tree" -xdev \( -type d -o -type f \) ! -gid "$service_gid" -print -quit)" ]] || \
    die "restored $role tree contains an entry outside service gid custody"
  while IFS= read -r -d '' readonly_file; do
    relative_path="${readonly_file#"$tree"/}"
    mode="$(stat -c %a "$readonly_file")"
    if [[ "$role" == "mail" \
       && "$relative_path" =~ ^workspace/clients/[^/]+/projects/[^/]+/00-mail/[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}(/attachments)?$ \
       && "$mode" == "500" ]]; then
      continue
    fi
    die "restored $role tree contains an unsupported read-only directory"
  done < <(find "$tree" -xdev -type d ! -perm -u+rwx -print0)
  [[ -z "$(find "$tree" -xdev -type f ! -perm -u+r -print -quit)" ]] || \
    die "restored $role tree contains a file the service cannot read"
  while IFS= read -r -d '' readonly_file; do
    relative_path="${readonly_file#"$tree"/}"
    mode="$(stat -c %a "$readonly_file")"
    if [[ "$role" == "open-design" \
       && "$relative_path" == e2e-inbox/*.pdf \
       && "${relative_path#e2e-inbox/}" != */* \
       && "$mode" == "400" ]]; then
      continue
    fi
    if [[ "$role" == "open-design" \
       && "$relative_path" =~ ^agent-home/\.local/share/opencode/snapshot/global/[a-f0-9]{40}/objects/[a-f0-9]{2}/[a-f0-9]{38}$ \
       && "$mode" == "444" ]]; then
      continue
    fi
    if [[ "$role" == "mail" \
       && "$relative_path" =~ ^workspace/clients/[^/]+/projects/[^/]+/00-mail/[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}/(original\.eml|message\.json|attachments/[^/]+)$ \
       && "$mode" == "400" ]]; then
      continue
    fi
    if [[ "$role" == "mail" \
       && "$relative_path" =~ ^workspace/clients/[^/]+/(client\.json|projects/[^/]+/project\.json)$ \
       && "$mode" == "400" ]]; then
      continue
    fi
    if [[ "$role" == "mail" \
       && "$relative_path" =~ ^(raw/[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}\.eml|attachments/[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}/[^/]+)$ \
       && "$mode" == "400" ]]; then
      continue
    fi
    die "restored $role tree contains an unsupported read-only file"
  done < <(find "$tree" -xdev -type f ! -perm -u+w -print0)
}

assert_service_tree_writable open-design "$verify_dir/open-design" "$open_design_uid" "$open_design_gid"
if [[ "$mail_exists" -eq 1 ]]; then assert_service_tree_writable mail "$verify_dir/mail-intake" "$mail_uid" "$mail_gid"; fi
if [[ "$auth_exists" -eq 1 ]]; then assert_service_tree_writable auth "$verify_dir/auth" "$auth_uid" "$auth_gid"; fi
if [[ "$gbrain_exists" -eq 1 ]]; then assert_service_tree_writable gbrain "$verify_dir/gbrain" "$gbrain_uid" "$gbrain_gid"; fi

restored_environment="$verify_dir/protected/factory-environment/value"
[[ -f "$restored_environment" && ! -L "$restored_environment" ]] || die "restored Factory environment is missing or unsafe"
restored_environment_metadata="$(stat -c '%u|%g|%a|%s|%h' "$restored_environment")"
[[ "$restored_environment_metadata" == "$environment_uid|$environment_gid|600|$environment_bytes|1" \
   && "$(sha256sum "$restored_environment" | awk '{print $1}')" == "$environment_hash" ]] || \
  die "restored Factory environment custody is invalid"
[[ "$(env_file_value_exact FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE "$restored_environment")" == "$KEY_PATH" ]] || \
  die "restored Factory environment is not bound to the exact CAD artifact-integrity authority path"
restored_auth_dir="$verify_dir/protected/factory-auth-secrets"
[[ -d "$restored_auth_dir" && ! -L "$restored_auth_dir" \
   && "$(stat -c %u "$restored_auth_dir")" == "$auth_uid" \
   && "$(stat -c %g "$restored_auth_dir")" == "$auth_gid" \
   && "$(stat -c %a "$restored_auth_dir")" == "700" ]] || \
  die "restored Factory auth-secret directory custody is invalid"
for index in "${!auth_secret_names[@]}"; do
  secret_name="${auth_secret_names[$index]}"
  restored_secret="$restored_auth_dir/$secret_name"
  [[ -f "$restored_secret" && ! -L "$restored_secret" ]] || die "restored Factory auth secret is missing: $secret_name"
  restored_secret_metadata="$(stat -c '%u|%g|%a|%s|%h' "$restored_secret")"
  [[ "$restored_secret_metadata" == "$auth_uid|$auth_gid|600|${auth_secret_bytes[$index]}|1" \
     && "$(sha256sum "$restored_secret" | awk '{print $1}')" == "${auth_secret_hashes[$index]}" ]] || \
    die "restored Factory auth secret custody is invalid: $secret_name"
done

open_design_integrity="$(sqlite3 "$verify_dir/open-design/app.sqlite" 'PRAGMA integrity_check;')"
[[ "$open_design_integrity" == "ok" ]] || die "Open Design SQLite integrity check failed"
mail_integrity="not_created"
if [[ "$mail_exists" -eq 1 && -f "$verify_dir/mail-intake/mail.sqlite3" ]]; then
  mail_integrity="$(sqlite3 "$verify_dir/mail-intake/mail.sqlite3" 'PRAGMA integrity_check;')"
  [[ "$mail_integrity" == "ok" ]] || die "mail SQLite integrity check failed"
fi
auth_integrity="not_created"
if [[ "$auth_exists" -eq 1 && -f "$verify_dir/auth/factory-auth.sqlite3" ]]; then
  auth_integrity="$(sqlite3 "$verify_dir/auth/factory-auth.sqlite3" 'PRAGMA integrity_check;')"
  [[ "$auth_integrity" == "ok" ]] || die "Factory auth SQLite integrity check failed"
fi
gbrain_integrity="not_created"
if [[ "$gbrain_exists" -eq 1 ]]; then
  while IFS= read -r database; do
    [[ "$(sqlite3 "$database" 'PRAGMA integrity_check;')" == "ok" ]] || die "Factory GBrain SQLite integrity check failed"
    gbrain_integrity="ok"
  done < <(find "$verify_dir/gbrain" -type f -name 'ns-*.db' -print)
fi

digest="$(sha256sum "$work_dir/data.tar.gz" | awk '{print $1}')"
image="$(docker inspect -f '{{.Config.Image}}' "$CONTAINER" 2>/dev/null || printf 'container-not-created')"
mail_image="$(docker inspect -f '{{.Config.Image}}' "$MAIL_CONTAINER" 2>/dev/null || printf 'container-not-created')"
created_at="$(date -u +'%Y-%m-%dT%H:%M:%SZ')"
generation_id="$(date -u +'%Y%m%dT%H%M%SZ')-$$"
cat > "$work_dir/manifest.txt" <<EOF
schema_version=3
generation_id=$generation_id
archive_file=data.tar.gz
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
open_design_uid=$open_design_uid
open_design_gid=$open_design_gid
mail_uid=$mail_uid
mail_gid=$mail_gid
auth_uid=$auth_uid
auth_gid=$auth_gid
gbrain_uid=$gbrain_uid
gbrain_gid=$gbrain_gid
archive_sha256=$digest
open_design_sqlite_integrity=$open_design_integrity
mail_sqlite_integrity=$mail_integrity
auth_sqlite_integrity=$auth_integrity
gbrain_sqlite_integrity=$gbrain_integrity
mail_orphan_report_sha256=$mail_orphan_report_sha256
cad_store_relative_path=open-design/factory-cad-artifacts
cad_authority_relative_path=authority/cad-artifact-hmac-key
cad_authority_mode=400
cad_authority_bytes=32
cad_authority_links=1
cad_projects=$cad_projects
cad_generations=$cad_generations
cad_artifact_bytes=$cad_bytes
cad_authentication=pass
cad_nonmutation=pass
environment_relative_path=protected/factory-environment/value
environment_uid=$environment_uid
environment_gid=$environment_gid
environment_mode=600
environment_bytes=$environment_bytes
environment_links=1
auth_secrets_relative_path=protected/factory-auth-secrets
auth_secrets_uid=$auth_uid
auth_secrets_gid=$auth_gid
auth_secrets_mode=700
EOF
for index in "${!auth_secret_names[@]}"; do
  secret_name="${auth_secret_names[$index]}"
  manifest_name="${secret_name//-/_}"
  {
    printf '%s_relative_path=protected/factory-auth-secrets/%s\n' "$manifest_name" "$secret_name"
    printf '%s_uid=%s\n' "$manifest_name" "$auth_uid"
    printf '%s_gid=%s\n' "$manifest_name" "$auth_gid"
    printf '%s_mode=600\n' "$manifest_name"
    printf '%s_bytes=%s\n' "$manifest_name" "${auth_secret_bytes[$index]}"
    printf '%s_links=1\n' "$manifest_name"
  } >>"$work_dir/manifest.txt"
done

generation_work="$(mktemp -d "$STAGE_DIR/.generation.XXXXXXXX")"
mv -T "$work_dir/data.tar.gz" "$generation_work/data.tar.gz"
mv -T "$work_dir/manifest.txt" "$generation_work/manifest.txt"
chmod 0400 "$generation_work/data.tar.gz" "$generation_work/manifest.txt"
chmod 0700 "$generation_work"
if [[ "$TEST_MODE" != "1" ]]; then chown -R root:root "$generation_work"; fi
sync -f "$generation_work/data.tar.gz"
sync -f "$generation_work/manifest.txt"
sync -f "$generation_work"

final_generation="$GENERATIONS_DIR/$generation_id"
[[ ! -e "$final_generation" && ! -L "$final_generation" ]] || die "Factory backup generation already exists"
mv -T "$generation_work" "$final_generation"
generation_work=""
sync -f "$GENERATIONS_DIR"

latest="$STAGE_DIR/LATEST"
if [[ -e "$latest" || -L "$latest" ]]; then
  [[ -f "$latest" && ! -L "$latest" \
     && "$(stat -c %u "$latest")" == "$expected_authority_uid" \
     && "$(stat -c %g "$latest")" == "$expected_authority_gid" \
     && "$(stat -c %a "$latest")" == "400" ]] || die "Factory LATEST pointer custody is invalid"
fi
latest_tmp="$STAGE_DIR/.LATEST.$$"
printf '%s\n' "$generation_id" >"$latest_tmp"
chmod 0400 "$latest_tmp"
if [[ "$TEST_MODE" != "1" ]]; then chown root:root "$latest_tmp"; fi
sync -f "$latest_tmp"
mv -T "$latest_tmp" "$latest"
sync -f "$latest"
sync -f "$STAGE_DIR"
published=1
log "verified immutable root-custodied generation $generation_id with $cad_projects authenticated CAD projects, $cad_generations CAD generations, and four Factory auth secrets"
