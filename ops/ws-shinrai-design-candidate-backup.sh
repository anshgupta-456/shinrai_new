#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
CONTRACT="${SHINRAI_DESIGN_BACKUP_CONTRACT:-$REPO/ops/lib/shinrai-design-candidate-backup-contract.sh}"
STAGE_ROOT="${SHINRAI_DESIGN_BACKUP_ROOT:-/var/lib/shinrai-backups/shinrai-design-candidate}"
STAGE_BASE="/var/lib/shinrai-backups"
DOCKER_VOLUME_ROOT="${SHINRAI_DOCKER_VOLUME_ROOT:-/var/lib/docker/volumes}"
LOCK_FILE="${SHINRAI_DESIGN_BACKUP_LOCK:-/run/lock/shinrai-design/candidate-backup.lock}"
CANDIDATE_ENV="${SHINRAI_DESIGN_CANDIDATE_ENV:-/home/dev/.shinrai/shinrai-design-candidate.env}"
STAGE_READER_GROUP="${SHINRAI_DESIGN_BACKUP_READER_GROUP:-dev}"
TEST_MODE="${SHINRAI_BACKUP_TEST_MODE:-0}"
if [[ "$TEST_MODE" == "1" ]]; then
  STAGE_BASE="${SHINRAI_DESIGN_BACKUP_BASE:-$(dirname "$STAGE_ROOT")}"
fi

log() { printf '[shinrai-design-backup] %s\n' "$*"; }
die() { log "ERROR: $*" >&2; exit 1; }

[[ -f "$CONTRACT" && ! -L "$CONTRACT" ]] || die "backup contract is missing or unsafe: $CONTRACT"
# shellcheck source=ops/lib/shinrai-design-candidate-backup-contract.sh
source "$CONTRACT"

if [[ "${1:-}" == "--print-contract" && "$#" -eq 1 ]]; then
  shinrai_design_backup_print_contract
  exit 0
fi
if [[ "${1:-}" == "--print-protected-contract" && "$#" -eq 1 ]]; then
  shinrai_design_backup_print_protected_contract
  exit 0
fi

case "${1:-}" in
  ""|--check-boundary|--print-protected-paths) ;;
  *) die "usage: $0 [--print-contract|--print-protected-contract|--check-boundary|--print-protected-paths]" ;;
esac
[[ "$#" -le 1 ]] || die "usage: $0 [--print-contract|--print-protected-contract|--check-boundary|--print-protected-paths]"

file_uid() { stat -c %u "$1" 2>/dev/null || stat -f %u "$1"; }
file_mode() { stat -c %a "$1" 2>/dev/null || stat -f %Lp "$1"; }
file_identity() { stat -c '%d:%i:%u:%a:%s' "$1" 2>/dev/null || stat -f '%d:%i:%u:%Lp:%z' "$1"; }

require_commands() {
  local command_name
  for command_name in "$@"; do
    command -v "$command_name" >/dev/null 2>&1 || die "missing command: $command_name"
  done
}

candidate_boundary_state() {
  local present_count=0 row volume volume_count inventory
  volume_count="${#SHINRAI_DESIGN_BACKUP_VOLUMES[@]}"
  inventory="$(docker volume ls --format '{{.Name}}')" || \
    die "cannot enumerate Docker volumes for the candidate boundary"
  for row in "${SHINRAI_DESIGN_BACKUP_VOLUMES[@]}"; do
    IFS='|' read -r _role volume _project _kind <<<"$row"
    if grep -Fxq "$volume" <<<"$inventory"; then
      present_count=$((present_count + 1))
    fi
  done
  if [[ "$present_count" -eq 0 ]]; then
    printf 'absent\n'
  elif [[ "$present_count" -eq "$volume_count" ]]; then
    printf 'complete\n'
  else
    die "candidate volume boundary is incomplete: found $present_count of $volume_count exact volumes"
  fi
}

require_commands docker stat realpath grep sha256sum

if [[ "${1:-}" == "--check-boundary" ]]; then
  candidate_boundary_state
  exit 0
fi

if [[ "$TEST_MODE" == "1" ]]; then
  [[ ( "$STAGE_BASE" == /tmp/* || "$STAGE_BASE" == /private/tmp/* ) && \
     ( "$STAGE_ROOT" == /tmp/* || "$STAGE_ROOT" == /private/tmp/* ) && \
     ( "$DOCKER_VOLUME_ROOT" == /tmp/* || "$DOCKER_VOLUME_ROOT" == /private/tmp/* ) && \
     ( "$LOCK_FILE" == /tmp/* || "$LOCK_FILE" == /private/tmp/* ) ]] || \
    die "test mode confines backup state, Docker fixtures, and its lock below /tmp"
else
  [[ "$(id -u)" -eq 0 ]] || die "run as root so every Docker volume is readable"
fi

if [[ "$(id -u)" -eq 0 ]]; then
  getent group "$STAGE_READER_GROUP" >/dev/null 2>&1 || die "backup reader group does not exist"
else
  STAGE_READER_GROUP="$(id -gn)"
fi

operator_uid="$(id -u)"
if [[ "$TEST_MODE" != "1" ]]; then
  operator_uid="$(id -u dev)" || die "deployment operator dev does not exist"
fi

path_has_safe_syntax() {
  local path="$1"
  [[ "$path" == /* && "$path" != *$'\n'* && "$path" != *$'\r'* ]] || return 1
  case "$path" in
    *'/../'*|*/..|*'/./'*|*/.|*'//'*) return 1 ;;
  esac
}

component_owner_is_trusted() {
  local uid="$1"
  [[ "$uid" == "0" || ( "$TEST_MODE" == "1" && "$uid" == "$(id -u)" ) ]]
}

# Walk from / without following a symlink and create only missing dedicated
# directories. Existing shared parents are inspected but never chmodded or
# chowned (in particular, /run/lock is never mutated).
ensure_root_controlled_directory() {
  local requested="$1" requested_mode="$2" current="" component uid
  path_has_safe_syntax "$requested" || die "unsafe backup control path: $requested"
  IFS='/' read -r -a components <<<"${requested#/}"
  current="/"
  for component in "${components[@]}"; do
    [[ -n "$component" ]] || continue
    if [[ "$current" == "/" ]]; then current="/$component"; else current="$current/$component"; fi
    if [[ -e "$current" || -L "$current" ]]; then
      [[ -d "$current" && ! -L "$current" ]] || die "backup control component is not a non-symlink directory: $current"
      uid="$(file_uid "$current")"
      component_owner_is_trusted "$uid" || die "backup control component is not root-owned: $current"
    else
      mkdir -m "$requested_mode" "$current" || die "could not create backup control directory: $current"
      [[ -d "$current" && ! -L "$current" ]] || die "backup control directory appeared unsafely: $current"
      uid="$(file_uid "$current")"
      component_owner_is_trusted "$uid" || die "new backup control directory has an unsafe owner: $current"
    fi
  done
}

path_is_within_approved_root() {
  local path_real="$1" root root_real
  for root in "${SHINRAI_DESIGN_BACKUP_APPROVED_PROTECTED_ROOTS[@]}"; do
    [[ -d "$root" && ! -L "$root" ]] || continue
    root_real="$(realpath "$root")"
    case "$path_real" in
      "$root_real"|"$root_real"/*) return 0 ;;
    esac
  done
  if [[ "$TEST_MODE" == "1" && -n "${SHINRAI_DESIGN_BACKUP_TEST_APPROVED_ROOT:-}" ]]; then
    root="${SHINRAI_DESIGN_BACKUP_TEST_APPROVED_ROOT}"
    [[ ( "$root" == /tmp/* || "$root" == /private/tmp/* ) && -d "$root" && ! -L "$root" ]] || return 1
    root_real="$(realpath "$root")"
    case "$path_real" in
      "$root_real"|"$root_real"/*) return 0 ;;
    esac
  fi
  return 1
}

env_value_without_sourcing() {
  local key="$1" count line value
  count="$(grep -Ec "^${key}=" "$CANDIDATE_ENV" || true)"
  [[ "$count" -eq 1 ]] || die "$key must occur exactly once in the candidate environment"
  line="$(grep -E "^${key}=" "$CANDIDATE_ENV")"
  value="${line#*=}"
  path_has_safe_syntax "$value" || die "$key must contain one safe absolute path"
  printf '%s' "$value"
}

declare -a protected_roles=()
declare -a protected_keys=()
declare -a protected_modes=()
declare -a protected_owner_policies=()
declare -a protected_paths=()
declare -a protected_path_hashes=()
candidate_env_inventory_hash=""

protected_file_owner_is_allowed() {
  local role="$1" real="$2" actual_uid="$3" owner_policy="$4" parent parent_uid parent_mode
  case "$owner_policy" in
    operator)
      [[ "$actual_uid" == "$operator_uid" ]] || die "protected file for $role is not owned by the deployment operator"
      ;;
    factory-service)
      [[ "$role" == "factory-cad-bridge-token" ]] || die "factory-service owner policy is allowed only for the Factory CAD bridge token"
      if [[ "$TEST_MODE" == "1" ]]; then
        [[ "$actual_uid" == "$(id -u)" ]] || die "protected file for $role is not owned by the test Factory service"
      else
        [[ "$actual_uid" == "1001" ]] || die "protected file for $role is not owned by the Factory service uid"
      fi
      parent="$(dirname "$real")"
      [[ -d "$parent" && ! -L "$parent" ]] || die "protected file parent for $role is unsafe"
      parent_uid="$(file_uid "$parent")"
      parent_mode="$(file_mode "$parent")"
      [[ "$parent_uid" == "$actual_uid" ]] || die "protected file parent for $role is not Factory-service owned"
      [[ "$parent_mode" == "700" ]] || die "protected file parent for $role has mode $parent_mode, expected 700"
      ;;
    *)
      die "unknown protected-file owner policy for $role"
      ;;
  esac
}

load_protected_inventory() {
  local candidate_real env_hash_before env_hash_after row role key mode owner_policy requested real actual_uid actual_mode prior
  [[ -f "$CANDIDATE_ENV" && ! -L "$CANDIDATE_ENV" ]] || die "candidate environment is missing or unsafe"
  candidate_real="$(realpath "$CANDIDATE_ENV")"
  path_is_within_approved_root "$candidate_real" || die "candidate environment resolves outside approved recovery roots"
  [[ "$(file_uid "$candidate_real")" == "$operator_uid" && "$(file_mode "$candidate_real")" == "600" ]] || \
    die "candidate environment must be operator-owned mode 0600"
  env_hash_before="$(sha256sum "$candidate_real" | awk '{print $1}')"

  for row in "${SHINRAI_DESIGN_BACKUP_PROTECTED_FILES[@]}"; do
    IFS='|' read -r role key mode owner_policy <<<"$row"
    owner_policy="${owner_policy:-operator}"
    [[ "$role" =~ ^[a-z0-9][a-z0-9-]*$ && "$key" =~ ^(__[a-z_]+__|[A-Z][A-Z0-9_]*)$ && "$mode" =~ ^[0-7]{3,4}$ && "$owner_policy" =~ ^[a-z][a-z-]*$ ]] || \
      die "invalid protected-file contract row"
    if [[ "$key" == "__candidate_env__" ]]; then requested="$candidate_real"; else requested="$(env_value_without_sourcing "$key")"; fi
    [[ -f "$requested" && ! -L "$requested" ]] || die "protected file for $role is missing or unsafe"
    real="$(realpath "$requested")"
    path_is_within_approved_root "$real" || die "protected file for $role resolves outside approved recovery roots"
    actual_uid="$(file_uid "$real")"
    actual_mode="$(file_mode "$real")"
    protected_file_owner_is_allowed "$role" "$real" "$actual_uid" "$owner_policy"
    [[ "$actual_mode" == "${mode#0}" ]] || die "protected file for $role has mode $actual_mode, expected $mode"
    if [[ "${#protected_paths[@]}" -gt 0 ]]; then
      for prior in "${protected_paths[@]}"; do
        [[ "$prior" != "$real" ]] || die "protected-file contract aliases one path across roles"
      done
    fi
    protected_roles+=("$role")
    protected_keys+=("$key")
    protected_modes+=("${mode#0}")
    protected_owner_policies+=("$owner_policy")
    protected_paths+=("$real")
    protected_path_hashes+=("$(printf '%s' "$real" | sha256sum | awk '{print $1}')")
  done
  env_hash_after="$(sha256sum "$candidate_real" | awk '{print $1}')"
  [[ "$env_hash_before" == "$env_hash_after" ]] || die "candidate environment changed while deriving protected paths"
  candidate_env_inventory_hash="$env_hash_after"
}

boundary_state="$(candidate_boundary_state)"
if [[ "${1:-}" == "--print-protected-paths" ]]; then
  if [[ "$boundary_state" == "absent" && ! -e "$CANDIDATE_ENV" && ! -L "$CANDIDATE_ENV" ]]; then
    exit 0
  fi
  load_protected_inventory
  printf '%s\n' "${protected_paths[@]}"
  exit 0
fi

if [[ "$boundary_state" == "absent" ]]; then
  log "candidate volumes are absent; nothing to back up"
  exit 0
fi

require_commands tar sqlite3 awk od flock find cp wc sync mktemp date

# Create only the dedicated lock subtree and backup tree. Shared ancestors are
# verified root-owned/non-symlink but their ownership and modes are untouched.
path_has_safe_syntax "$STAGE_BASE" || die "unsafe backup stage base"
case "$STAGE_ROOT" in
  "$STAGE_BASE"/*) ;;
  *) die "backup stage must remain below its dedicated base" ;;
esac
ensure_root_controlled_directory "$(dirname "$LOCK_FILE")" 0750
if [[ -e "$LOCK_FILE" || -L "$LOCK_FILE" ]]; then
  [[ -f "$LOCK_FILE" && ! -L "$LOCK_FILE" ]] || die "backup lock is not a regular non-symlink file"
  component_owner_is_trusted "$(file_uid "$LOCK_FILE")" || die "backup lock has an unsafe owner"
fi
exec 9>>"$LOCK_FILE"
flock -n 9 || die "another candidate backup is already running"
[[ "$(candidate_boundary_state)" == "complete" ]] || die "candidate boundary changed while acquiring the backup lock"

ensure_root_controlled_directory "$STAGE_BASE" 0755
ensure_root_controlled_directory "$STAGE_ROOT" 0750
ensure_root_controlled_directory "$STAGE_ROOT/generations" 0750
if [[ "$(id -u)" -eq 0 ]]; then
  chown root:root "$STAGE_BASE"
  chmod 0755 "$STAGE_BASE"
  chown "root:$STAGE_READER_GROUP" "$STAGE_ROOT" "$STAGE_ROOT/generations" "$(dirname "$LOCK_FILE")" "$LOCK_FILE"
  chmod 0750 "$STAGE_ROOT" "$STAGE_ROOT/generations" "$(dirname "$LOCK_FILE")"
  chmod 0640 "$LOCK_FILE"
fi

load_protected_inventory

volume_count="${#SHINRAI_DESIGN_BACKUP_VOLUMES[@]}"
protected_count="${#protected_roles[@]}"
generation_id="$(date -u +'%Y%m%dT%H%M%SZ')-$$"
work_dir="$(mktemp -d "$STAGE_ROOT/.generation.XXXXXXXX")"
payload="$work_dir/payload"
mkdir -p "$payload/volumes" "$payload/protected"
paused_containers=()
backup_complete=0

cleanup() {
  local cleanup_status=$? index
  for ((index=${#paused_containers[@]} - 1; index >= 0; index--)); do
    docker unpause "${paused_containers[$index]}" >/dev/null 2>&1 || \
      log "CRITICAL: could not resume container ${paused_containers[$index]} during cleanup"
  done
  if [[ "$backup_complete" -ne 1 && -d "$work_dir" ]]; then
    find "$work_dir" -depth -delete 2>/dev/null || true
  fi
  exit "$cleanup_status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

declare -a roles=()
declare -a volumes=()
declare -a projects=()
declare -a kinds=()
declare -a mountpoints=()
declare -a attached_containers=()
declare -a inactive_containers=()
declare -a protected_hashes=()
declare -a protected_bytes=()
declare -a protected_identities=()

contains_line() {
  local needle="$1" candidate
  shift
  for candidate in "$@"; do [[ "$candidate" == "$needle" ]] && return 0; done
  return 1
}

for row in "${SHINRAI_DESIGN_BACKUP_VOLUMES[@]}"; do
  IFS='|' read -r role volume project kind <<<"$row"
  [[ "$role" =~ ^[a-z0-9][a-z0-9-]*$ && "$volume" =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]*$ ]] || die "invalid literal in backup contract"
  driver="$(docker volume inspect "$volume" --format '{{.Driver}}')"
  [[ "$driver" == "local" ]] || die "volume $volume uses unsupported driver $driver"
  actual_project="$(docker volume inspect "$volume" --format '{{ index .Labels "com.docker.compose.project" }}')"
  [[ "$actual_project" == "$project" ]] || die "volume $volume belongs to compose project $actual_project, expected $project"
  mountpoint="$(docker volume inspect "$volume" --format '{{.Mountpoint}}')"
  [[ -d "$mountpoint" && ! -L "$mountpoint" ]] || die "unsafe mountpoint for $volume"
  mountpoint="$(realpath "$mountpoint")"
  expected_mountpoint="$(realpath "$DOCKER_VOLUME_ROOT")/$volume/_data"
  [[ "$mountpoint" == "$expected_mountpoint" ]] || die "volume $volume resolved outside its exact Docker volume boundary"
  roles+=("$role"); volumes+=("$volume"); projects+=("$project"); kinds+=("$kind"); mountpoints+=("$mountpoint")

  while IFS= read -r container_id; do
    [[ -n "$container_id" ]] || continue
    container_project="$(docker inspect "$container_id" --format '{{ index .Config.Labels "com.docker.compose.project" }}')"
    [[ "$container_project" == "$project" ]] || die "container $container_id from project $container_project is attached to protected volume $volume"
    contains_line "$container_id" "${attached_containers[@]}" || attached_containers+=("$container_id")
  done < <(docker ps -aq --filter "volume=$volume")
done

[[ "${#attached_containers[@]}" -gt 0 ]] || die "candidate volumes exist but no candidate containers are attached"

for container_id in "${attached_containers[@]}"; do
  state="$(docker inspect "$container_id" --format '{{.State.Status}}|{{.State.Running}}|{{.State.Paused}}|{{.State.Restarting}}')"
  IFS='|' read -r status running paused restarting <<<"$state"
  [[ "$restarting" == "false" ]] || die "container $container_id is restarting; refusing an unstable snapshot"
  if [[ "$running" == "true" && "$paused" == "false" ]]; then
    docker pause "$container_id" >/dev/null
    [[ "$(docker inspect "$container_id" --format '{{.State.Paused}}')" == "true" ]] || die "container did not enter paused state: $container_id"
    paused_containers+=("$container_id")
  elif [[ "$running" != "true" && "$status" != "exited" && "$status" != "created" ]]; then
    die "container $container_id is in unsupported state $status"
  elif [[ "$running" != "true" ]]; then
    service="$(docker inspect "$container_id" --format '{{ index .Config.Labels "com.docker.compose.service" }}')"
    restart_policy="$(docker inspect "$container_id" --format '{{.HostConfig.RestartPolicy.Name}}')"
    [[ "$service" == "identity-seed" && "$restart_policy" == "no" ]] || die "unexpected inactive writer $container_id ($service) is attached to protected state"
    inactive_containers+=("$container_id")
  fi
done

for index in "${!volumes[@]}"; do
  volume="${volumes[$index]}"; project="${projects[$index]}"
  while IFS= read -r container_id; do
    [[ -n "$container_id" ]] || continue
    contains_line "$container_id" "${attached_containers[@]}" || die "container attachment changed while freezing $volume"
    [[ "$(docker inspect "$container_id" --format '{{ index .Config.Labels "com.docker.compose.project" }}')" == "$project" ]] || die "container ownership changed while freezing $volume"
    running="$(docker inspect "$container_id" --format '{{.State.Running}}')"
    paused="$(docker inspect "$container_id" --format '{{.State.Paused}}')"
    [[ "$running" != "true" || "$paused" == "true" ]] || die "writer remained active on $volume"
  done < <(docker ps -aq --filter "volume=$volume")
done

for index in "${!volumes[@]}"; do
  role="${roles[$index]}"; mountpoint="${mountpoints[$index]}"; destination="$payload/volumes/$role"
  mkdir -p "$destination"
  unsafe="$(find "$mountpoint" \( -type b -o -type c -o -type p -o -type s -o -type l \) -print -quit)"
  [[ -z "$unsafe" ]] || die "unsupported special file in $role volume"
  unsafe="$(find "$mountpoint" -type f -links +1 -print -quit)"
  [[ -z "$unsafe" ]] || die "unsupported multi-link file in $role volume"
  while IFS= read -r -d '' source_path; do
    [[ "$source_path" != *$'\n'* && "$source_path" != *$'\r'* ]] || die "newline-bearing path in $role volume cannot be represented safely"
  done < <(find "$mountpoint" -print0)
  tar --acls --xattrs --numeric-owner --one-file-system -C "$mountpoint" -cpf - . | tar --acls --xattrs --numeric-owner -C "$destination" -xpf -
done

# Capture the exact path-selected credential/configuration inventory while the
# edition writers remain frozen. Each source is hashed before and after its
# copy; the source is rehashed once more before the consistency boundary opens.
[[ "$(sha256sum "${protected_paths[0]}" | awk '{print $1}')" == "$candidate_env_inventory_hash" ]] || \
  die "candidate environment changed after deriving protected paths"
for index in "${!protected_roles[@]}"; do
  role="${protected_roles[$index]}"; source_path="${protected_paths[$index]}"
  destination="$payload/protected/$role"
  mkdir -p "$destination"
  [[ -f "$source_path" && ! -L "$source_path" ]] || die "protected file became unsafe while capturing role $role"
  actual_uid="$(file_uid "$source_path")"
  actual_mode="$(file_mode "$source_path")"
  protected_file_owner_is_allowed "$role" "$source_path" "$actual_uid" "${protected_owner_policies[$index]}"
  [[ "$actual_mode" == "${protected_modes[$index]}" ]] || die "protected file metadata changed while capturing role $role"
  source_identity_before="$(file_identity "$source_path")"
  before_hash="$(sha256sum "$source_path" | awk '{print $1}')"
  cp --no-dereference --preserve=mode,timestamps -- "$source_path" "$destination/value"
  [[ -f "$destination/value" && ! -L "$destination/value" ]] || die "protected copy is not a regular file for role $role"
  [[ "$(file_mode "$destination/value")" == "${protected_modes[$index]}" ]] || die "protected copy mode changed for role $role"
  source_identity_after="$(file_identity "$source_path")"
  after_hash="$(sha256sum "$source_path" | awk '{print $1}')"
  copied_hash="$(sha256sum "$destination/value" | awk '{print $1}')"
  [[ "$source_identity_before" == "$source_identity_after" && "$before_hash" == "$after_hash" && "$before_hash" == "$copied_hash" ]] || \
    die "protected file changed while capturing role $role"
  protected_hashes+=("$copied_hash")
  protected_bytes+=("$(stat -c %s "$destination/value" 2>/dev/null || stat -f %z "$destination/value")")
  protected_identities+=("$source_identity_after")
done

for index in "${!volumes[@]}"; do
  volume="${volumes[$index]}"; project="${projects[$index]}"
  current_mountpoint="$(docker volume inspect "$volume" --format '{{.Mountpoint}}')"
  [[ "$(realpath "$current_mountpoint")" == "${mountpoints[$index]}" ]] || die "mountpoint changed during snapshot: $volume"
  while IFS= read -r container_id; do
    [[ -n "$container_id" ]] || continue
    contains_line "$container_id" "${attached_containers[@]}" || die "container attached during snapshot: $volume"
    [[ "$(docker inspect "$container_id" --format '{{ index .Config.Labels "com.docker.compose.project" }}')" == "$project" ]] || die "container ownership changed during snapshot: $volume"
    running="$(docker inspect "$container_id" --format '{{.State.Running}}')"; paused="$(docker inspect "$container_id" --format '{{.State.Paused}}')"
    [[ "$running" != "true" || "$paused" == "true" ]] || die "writer became active during snapshot: $volume"
  done < <(docker ps -aq --filter "volume=$volume")
done

for container_id in "${inactive_containers[@]}"; do
  [[ "$(docker inspect "$container_id" --format '{{.State.Running}}')" == "false" ]] || die "inactive writer started during the snapshot: $container_id"
done
for container_id in "${paused_containers[@]}"; do
  [[ "$(docker inspect "$container_id" --format '{{.State.Paused}}')" == "true" ]] || die "writer left paused state during the snapshot: $container_id"
done
for index in "${!protected_paths[@]}"; do
  [[ -f "${protected_paths[$index]}" && ! -L "${protected_paths[$index]}" ]] || \
    die "protected file became unsafe before releasing the snapshot boundary"
  [[ "$(file_identity "${protected_paths[$index]}")" == "${protected_identities[$index]}" && \
     "$(sha256sum "${protected_paths[$index]}" | awk '{print $1}')" == "${protected_hashes[$index]}" ]] || \
    die "protected file changed before releasing the snapshot boundary"
done

resume_failed=0
for ((index=${#paused_containers[@]} - 1; index >= 0; index--)); do
  if ! docker unpause "${paused_containers[$index]}" >/dev/null; then log "CRITICAL: failed to resume container ${paused_containers[$index]}"; resume_failed=1; fi
done
paused_containers=()
[[ "$resume_failed" -eq 0 ]] || die "one or more candidate writers could not be resumed"

is_sqlite_file() {
  local file="$1" magic
  magic="$(od -An -tx1 -N16 "$file" 2>/dev/null | tr -d ' \n')"
  [[ "$magic" == "53514c69746520666f726d6174203300" ]]
}

verify_sqlite_tree() {
  local root="$1" count=0 file result
  while IFS= read -r -d '' file; do
    is_sqlite_file "$file" || continue
    result="$(sqlite3 -readonly "$file" 'PRAGMA integrity_check;' 2>/dev/null)" || die "SQLite verification could not open ${file#"$payload/"}"
    [[ "$result" == "ok" ]] || die "SQLite integrity failed for ${file#"$payload/"}"
    count=$((count + 1))
  done < <(find "$root" -type f -print0)
  printf '%s' "$count"
}

sqlite_count="$(verify_sqlite_tree "$payload/volumes")"
for index in "${!roles[@]}"; do
  [[ "${kinds[$index]}" == "sqlite" ]] || continue
  role="${roles[$index]}"; role_sqlite_count="$(verify_sqlite_tree "$payload/volumes/$role")"
  [[ "$role_sqlite_count" -gt 0 ]] || die "required SQLite volume $role contains no SQLite database"
done

file_count() { find "$1" -type f | wc -l | tr -d ' '; }
logical_bytes() {
  if stat -c %s "$1" >/dev/null 2>&1; then
    find "$1" -type f -exec stat -c '%s' {} + | awk '{total += $1} END {print total + 0}'
  else
    find "$1" -type f -exec stat -f '%z' {} + | awk '{total += $1} END {print total + 0}'
  fi
}

archive_tmp="$work_dir/${SHINRAI_DESIGN_BACKUP_ARCHIVE_NAME}.tmp"
tar -C "$payload" -czf "$archive_tmp" volumes protected
archive_sha256="$(sha256sum "$archive_tmp" | awk '{print $1}')"
[[ "$archive_sha256" =~ ^[a-f0-9]{64}$ ]] || die "archive digest generation failed"

manifest_tmp="$work_dir/manifest.txt.tmp"
{
  printf 'schema_version=%s\n' "$SHINRAI_DESIGN_BACKUP_SCHEMA_VERSION"
  printf 'generation_id=%s\n' "$generation_id"
  printf 'created_at=%s\n' "$(date -u +'%Y-%m-%dT%H:%M:%SZ')"
  printf 'archive_file=%s\n' "$SHINRAI_DESIGN_BACKUP_ARCHIVE_NAME"
  printf 'archive_sha256=%s\n' "$archive_sha256"
  printf 'volume_count=%s\n' "$volume_count"
  printf 'protected_count=%s\n' "$protected_count"
  printf 'sqlite_count=%s\n' "$sqlite_count"
  for index in "${!roles[@]}"; do
    role="${roles[$index]}"
    printf 'volume.%s.name=%s\n' "$role" "${volumes[$index]}"
    printf 'volume.%s.file_count=%s\n' "$role" "$(file_count "$payload/volumes/$role")"
    printf 'volume.%s.logical_bytes=%s\n' "$role" "$(logical_bytes "$payload/volumes/$role")"
  done
  for index in "${!protected_roles[@]}"; do
    role="${protected_roles[$index]}"
    printf 'protected.%s.env_key=%s\n' "$role" "${protected_keys[$index]}"
    printf 'protected.%s.path_sha256=%s\n' "$role" "${protected_path_hashes[$index]}"
    printf 'protected.%s.content_sha256=%s\n' "$role" "${protected_hashes[$index]}"
    printf 'protected.%s.logical_bytes=%s\n' "$role" "${protected_bytes[$index]}"
    printf 'protected.%s.mode=%s\n' "$role" "${protected_modes[$index]}"
  done
} >"$manifest_tmp"

mv -T "$archive_tmp" "$work_dir/$SHINRAI_DESIGN_BACKUP_ARCHIVE_NAME"
mv -T "$manifest_tmp" "$work_dir/manifest.txt"
chmod 0440 "$work_dir/$SHINRAI_DESIGN_BACKUP_ARCHIVE_NAME" "$work_dir/manifest.txt"
sync -f "$work_dir/$SHINRAI_DESIGN_BACKUP_ARCHIVE_NAME"
sync -f "$work_dir/manifest.txt"

final_dir="$STAGE_ROOT/generations/$generation_id"
[[ ! -e "$final_dir" && ! -L "$final_dir" ]] || die "generation already exists: $generation_id"
find "$payload" -depth -delete
rmdir "$payload" 2>/dev/null || true
if [[ "$(id -u)" -eq 0 ]]; then chown -R "root:$STAGE_READER_GROUP" "$work_dir"; fi
find "$work_dir" -type d -exec chmod 0550 {} +
find "$work_dir" -type f -exec chmod 0440 {} +
mv -T "$work_dir" "$final_dir"
sync -f "$STAGE_ROOT/generations"

latest_tmp="$STAGE_ROOT/.LATEST.$$"
printf '%s\n' "$generation_id" >"$latest_tmp"
chmod 0440 "$latest_tmp"
if [[ "$(id -u)" -eq 0 ]]; then chown "root:$STAGE_READER_GROUP" "$latest_tmp"; fi
mv -T "$latest_tmp" "$STAGE_ROOT/LATEST"
sync -f "$STAGE_ROOT/LATEST"
sync -f "$STAGE_ROOT"
backup_complete=1
log "verified read-only generation staged: $generation_id ($volume_count volumes, $protected_count protected files, $sqlite_count SQLite databases)"
