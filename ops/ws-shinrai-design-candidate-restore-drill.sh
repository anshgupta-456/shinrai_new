#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
CONTRACT="${SHINRAI_DESIGN_BACKUP_CONTRACT:-$REPO/ops/lib/shinrai-design-candidate-backup-contract.sh}"
STAGE_ROOT="${SHINRAI_DESIGN_BACKUP_ROOT:-/var/lib/shinrai-backups/shinrai-design-candidate}"
SCRATCH_PARENT="${SHINRAI_DESIGN_RESTORE_SCRATCH_ROOT:-/tmp}"
GENERATION_ID=""
KEEP_SCRATCH=0
TEST_MODE="${SHINRAI_BACKUP_TEST_MODE:-0}"

log() { printf '[shinrai-design-restore-drill] %s\n' "$*"; }
die() { log "ERROR: $*" >&2; exit 1; }

while [[ "$#" -gt 0 ]]; do
  case "$1" in
    --generation)
      [[ "$#" -ge 2 ]] || die "--generation requires an ID"
      GENERATION_ID="$2"
      shift 2
      ;;
    --keep-scratch)
      KEEP_SCRATCH=1
      shift
      ;;
    *) die "usage: $0 [--generation ID] [--keep-scratch]" ;;
  esac
done

if [[ "$TEST_MODE" != "1" && "$(id -u)" -ne 0 ]]; then
  command -v sudo >/dev/null 2>&1 || die "sudo is required for root-only candidate recovery custody"
  restore_args=()
  [[ -z "$GENERATION_ID" ]] || restore_args+=(--generation "$GENERATION_ID")
  [[ "$KEEP_SCRATCH" -eq 0 ]] || restore_args+=(--keep-scratch)
  exec sudo -n env \
    SHINRAI_WS_ROOT="$REPO" \
    SHINRAI_DESIGN_BACKUP_CONTRACT="$CONTRACT" \
    SHINRAI_DESIGN_BACKUP_ROOT="$STAGE_ROOT" \
    SHINRAI_DESIGN_RESTORE_SCRATCH_ROOT="$SCRATCH_PARENT" \
    "$0" "${restore_args[@]}"
fi

for command_name in tar sqlite3 sha256sum find awk od realpath stat; do
  command -v "$command_name" >/dev/null 2>&1 || die "missing command: $command_name"
done
[[ -f "$CONTRACT" && ! -L "$CONTRACT" ]] || die "backup contract is missing or unsafe: $CONTRACT"
# shellcheck source=ops/lib/shinrai-design-candidate-backup-contract.sh
source "$CONTRACT"

stage_real="$(realpath "$STAGE_ROOT")"
[[ -d "$stage_real" && ! -L "$STAGE_ROOT" ]] || die "backup stage is missing or unsafe"
if [[ "$TEST_MODE" == "1" ]]; then
  expected_authority_uid="$(id -u)"; expected_authority_gid="$(stat -c %g "$STAGE_ROOT" 2>/dev/null || stat -f %g "$STAGE_ROOT")"
  case "$stage_real" in /tmp/*|/private/tmp/*) ;; *) die "test backup stage must remain temporary" ;; esac
else
  [[ "$STAGE_ROOT" == "/var/lib/shinrai-backups/shinrai-design-candidate" ]] || \
    die "production candidate backup stage is not canonical"
  expected_authority_uid=0; expected_authority_gid=0
fi
file_uid() { stat -c %u "$1" 2>/dev/null || stat -f %u "$1"; }
file_gid() { stat -c %g "$1" 2>/dev/null || stat -f %g "$1"; }
file_mode() { stat -c %a "$1" 2>/dev/null || stat -f %Lp "$1"; }
file_links() { stat -c %h "$1" 2>/dev/null || stat -f %l "$1"; }
[[ "$(file_uid "$STAGE_ROOT")" == "$expected_authority_uid" \
   && "$(file_gid "$STAGE_ROOT")" == "$expected_authority_gid" \
   && "$(file_mode "$STAGE_ROOT")" == "700" ]] || die "candidate backup stage custody is invalid"
generations="$STAGE_ROOT/generations"
[[ -d "$generations" && ! -L "$generations" \
   && "$(file_uid "$generations")" == "$expected_authority_uid" \
   && "$(file_gid "$generations")" == "$expected_authority_gid" \
   && "$(file_mode "$generations")" == "700" ]] || die "candidate generation-root custody is invalid"
if [[ -z "$GENERATION_ID" ]]; then
  latest="$STAGE_ROOT/LATEST"
  [[ -f "$latest" && ! -L "$latest" \
     && "$(file_uid "$latest")" == "$expected_authority_uid" \
     && "$(file_gid "$latest")" == "$expected_authority_gid" \
     && "$(file_mode "$latest")" == "400" \
     && "$(file_links "$latest")" == "1" ]] || die "LATEST pointer custody is invalid"
  [[ "$(wc -l <"$latest" | tr -d ' ')" -eq 1 ]] || die "LATEST pointer has an invalid schema"
  IFS= read -r GENERATION_ID <"$latest"
fi
[[ "$GENERATION_ID" =~ ^[0-9]{8}T[0-9]{6}Z-[0-9]+$ ]] || die "generation ID is invalid"

generation="$STAGE_ROOT/generations/$GENERATION_ID"
[[ -d "$generation" && ! -L "$generation" \
   && "$(file_uid "$generation")" == "$expected_authority_uid" \
   && "$(file_gid "$generation")" == "$expected_authority_gid" \
   && "$(file_mode "$generation")" == "700" ]] || die "generation custody is invalid"
generation_real="$(realpath "$generation")"
[[ "$generation_real" == "$stage_real/generations/$GENERATION_ID" ]] || die "generation escaped the backup stage"
manifest="$generation/manifest.txt"
archive="$generation/$SHINRAI_DESIGN_BACKUP_ARCHIVE_NAME"
[[ -f "$manifest" && ! -L "$manifest" && -f "$archive" && ! -L "$archive" ]] || \
  die "generation files are missing or unsafe"
for generation_file in "$manifest" "$archive"; do
  [[ "$(file_uid "$generation_file")" == "$expected_authority_uid" \
     && "$(file_gid "$generation_file")" == "$expected_authority_gid" \
     && "$(file_mode "$generation_file")" == "400" \
     && "$(file_links "$generation_file")" == "1" ]] || die "candidate generation file custody is invalid"
done

manifest_value() {
  local key="$1" count value
  count="$(grep -Ec "^${key}=" "$manifest" || true)"
  [[ "$count" -eq 1 ]] || die "manifest key $key must occur exactly once"
  value="$(grep -E "^${key}=" "$manifest")"
  printf '%s' "${value#*=}"
}

path_has_safe_syntax() {
  local path="$1"
  [[ "$path" == /* && "$path" != *$'\n'* && "$path" != *$'\r'* ]] || return 1
  case "$path" in *'/../'*|*/..|*'/./'*|*/.|*'//'*) return 1 ;; esac
}

environment_path_value_exact() {
  local source="$1" key="$2" count line value
  count="$(grep -Ec "^${key}=" "$source" || true)"
  [[ "$count" -eq 1 ]] || die "restored $source must declare $key exactly once"
  line="$(grep -E "^${key}=" "$source")"; value="${line#*=}"
  path_has_safe_syntax "$value" || die "restored $source has an unsafe $key path"
  printf '%s' "$value"
}

assert_protected_path_binding() {
  local role="$1" actual_path="$2" expected_hash actual_hash
  expected_hash="$(manifest_value "protected\\.${role}\\.path_sha256")"
  actual_hash="$(printf '%s' "$actual_path" | sha256sum | awk '{print $1}')"
  [[ "$actual_hash" == "$expected_hash" ]] || die "restored recovery configuration does not bind protected role $role"
}

[[ "$(manifest_value schema_version)" == "$SHINRAI_DESIGN_BACKUP_SCHEMA_VERSION" ]] || die "manifest schema mismatch"
[[ "$(manifest_value generation_id)" == "$GENERATION_ID" ]] || die "manifest generation mismatch"
[[ "$(manifest_value archive_file)" == "$SHINRAI_DESIGN_BACKUP_ARCHIVE_NAME" ]] || die "manifest archive name mismatch"
expected_sha256="$(manifest_value archive_sha256)"
[[ "$expected_sha256" =~ ^[a-f0-9]{64}$ ]] || die "manifest archive digest is invalid"
actual_sha256="$(sha256sum "$archive" | awk '{print $1}')"
[[ "$actual_sha256" == "$expected_sha256" ]] || die "archive digest mismatch"
[[ "$(manifest_value volume_count)" == "${#SHINRAI_DESIGN_BACKUP_VOLUMES[@]}" ]] || die "manifest volume count mismatch"
[[ "$(manifest_value protected_count)" == "${#SHINRAI_DESIGN_BACKUP_PROTECTED_FILES[@]}" ]] || \
  die "manifest protected-file count mismatch"
expected_sqlite_count="$(manifest_value sqlite_count)"
[[ "$expected_sqlite_count" =~ ^[0-9]+$ ]] || die "manifest SQLite count is invalid"
created_at="$(manifest_value created_at)"
[[ "$created_at" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$ ]] || die "manifest creation time is invalid"
expected_manifest_lines=$((8 + 3 * ${#SHINRAI_DESIGN_BACKUP_VOLUMES[@]} + 9 * ${#SHINRAI_DESIGN_BACKUP_PROTECTED_FILES[@]}))
[[ "$(wc -l <"$manifest" | tr -d ' ')" -eq "$expected_manifest_lines" ]] || die "manifest has undeclared fields"

for row in "${SHINRAI_DESIGN_BACKUP_VOLUMES[@]}"; do
  IFS='|' read -r role volume _project _kind <<<"$row"
  [[ "$(manifest_value "volume\.${role}\.name")" == "$volume" ]] || die "manifest volume contract mismatch for $role"
  files="$(manifest_value "volume\.${role}\.file_count")"
  bytes="$(manifest_value "volume\.${role}\.logical_bytes")"
  [[ "$files" =~ ^[0-9]+$ && "$bytes" =~ ^[0-9]+$ ]] || die "invalid inventory counters for $role"
done
for row in "${SHINRAI_DESIGN_BACKUP_PROTECTED_FILES[@]}"; do
  IFS='|' read -r role env_key mode owner_policy <<<"$row"
  [[ "$(manifest_value "protected\.${role}\.env_key")" == "$env_key" ]] || \
    die "manifest protected-file contract mismatch for $role"
  path_sha256="$(manifest_value "protected\.${role}\.path_sha256")"
  content_sha256="$(manifest_value "protected\.${role}\.content_sha256")"
  bytes="$(manifest_value "protected\.${role}\.logical_bytes")"
  recorded_mode="$(manifest_value "protected\.${role}\.mode")"
  recorded_uid="$(manifest_value "protected\.${role}\.uid")"
  recorded_gid="$(manifest_value "protected\.${role}\.gid")"
  recorded_links="$(manifest_value "protected\.${role}\.links")"
  recorded_owner_policy="$(manifest_value "protected\.${role}\.owner_policy")"
  [[ "$path_sha256" =~ ^[a-f0-9]{64}$ && "$content_sha256" =~ ^[a-f0-9]{64}$ ]] || \
    die "invalid protected-file digest for $role"
  [[ "$bytes" =~ ^[0-9]+$ && "$recorded_uid" =~ ^[0-9]+$ && "$recorded_gid" =~ ^[0-9]+$ \
     && "$recorded_mode" == "${mode#0}" && "$recorded_links" == "1" \
     && "$recorded_owner_policy" == "$owner_policy" ]] || \
    die "invalid protected-file inventory for $role"
  if [[ "$role" == "factory-cad-artifact-hmac-key" ]]; then
    [[ "$bytes" == "32" && "$recorded_mode" == "400" ]] || \
      die "Factory CAD artifact-integrity key recovery inventory is invalid"
  fi
done

scratch_parent_real="$(realpath "$SCRATCH_PARENT")"
case "$scratch_parent_real" in
  /tmp|/tmp/*|/private/tmp|/private/tmp/*) ;;
  *) die "restore scratch parent must resolve under /tmp" ;;
esac
[[ "$scratch_parent_real" != "$stage_real" && "$stage_real" != "$scratch_parent_real"/* ]] || \
  die "restore scratch cannot overlap the backup stage"
scratch="$(mktemp -d "$scratch_parent_real/shinrai-design-restore.XXXXXXXX")"
cleanup() {
  local cleanup_status=$?
  if [[ "$KEEP_SCRATCH" -eq 0 && -d "$scratch" ]]; then
    find "$scratch" -depth -delete 2>/dev/null || true
  fi
  exit "$cleanup_status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# Reject absolute paths, dot-dot traversal, undeclared roots, and ambiguous
# newline-bearing entries before extraction. GNU tar also refuses link escape
# while materializing into this newly created, empty directory.
member_count=0
while IFS= read -r member; do
  [[ -n "$member" && "$member" != *$'\r'* ]] || die "archive contains an invalid member name"
  [[ "$member" != /* && "$member" != ../* && "$member" != */../* && "$member" != */.. ]] || \
    die "archive member escapes scratch"
  [[ "$member" == "volumes" || "$member" == "volumes/" || "$member" == volumes/* || \
     "$member" == "protected" || "$member" == "protected/" || "$member" == protected/* ]] || \
    die "archive contains an unexpected root"
  member_count=$((member_count + 1))
done < <(tar -tzf "$archive")
[[ "$member_count" -gt 0 ]] || die "archive is empty"

while IFS= read -r listing; do
  member_type="${listing:0:1}"
  case "$member_type" in
    -|d) ;;
    *) die "archive contains a link or special-file member" ;;
  esac
done < <(tar -tvzf "$archive")

if [[ "$TEST_MODE" == "1" ]]; then
  tar --no-same-owner --acls --xattrs -xpzf "$archive" -C "$scratch"
else
  tar --same-owner --same-permissions --numeric-owner --acls --xattrs -xpzf "$archive" -C "$scratch"
fi
[[ -d "$scratch/volumes" && ! -L "$scratch/volumes" ]] || die "restored volume root is missing or unsafe"
[[ -d "$scratch/protected" && ! -L "$scratch/protected" ]] || die "restored protected-file root is missing or unsafe"

is_sqlite_file() {
  local file="$1" magic
  magic="$(od -An -tx1 -N16 "$file" 2>/dev/null | tr -d ' \n')"
  [[ "$magic" == "53514c69746520666f726d6174203300" ]]
}

file_count() { find "$1" -type f | wc -l | tr -d ' '; }
logical_bytes() {
  if stat -c %s "$1" >/dev/null 2>&1; then
    find "$1" -type f -exec stat -c '%s' {} + | awk '{total += $1} END {print total + 0}'
  else
    find "$1" -type f -exec stat -f '%z' {} + | awk '{total += $1} END {print total + 0}'
  fi
}

restored_role_count="$(find "$scratch/volumes" -mindepth 1 -maxdepth 1 -type d | wc -l | tr -d ' ')"
[[ "$restored_role_count" -eq "${#SHINRAI_DESIGN_BACKUP_VOLUMES[@]}" ]] || die "restored volume directory count mismatch"
[[ "$(find "$scratch/volumes" -mindepth 1 -maxdepth 1 | wc -l | tr -d ' ')" -eq "$restored_role_count" ]] || \
  die "restored volume root contains undeclared non-directory entries"
sqlite_count=0
for row in "${SHINRAI_DESIGN_BACKUP_VOLUMES[@]}"; do
  IFS='|' read -r role _volume _project kind <<<"$row"
  restored="$scratch/volumes/$role"
  [[ -d "$restored" && ! -L "$restored" ]] || die "restored volume $role is missing or unsafe"
  expected_files="$(manifest_value "volume\.${role}\.file_count")"
  expected_bytes="$(manifest_value "volume\.${role}\.logical_bytes")"
  [[ "$(file_count "$restored")" == "$expected_files" ]] || die "file count mismatch for $role"
  [[ "$(logical_bytes "$restored")" == "$expected_bytes" ]] || die "logical byte count mismatch for $role"
  role_sqlite_count=0
  while IFS= read -r -d '' file; do
    is_sqlite_file "$file" || continue
    result="$(sqlite3 -readonly "$file" 'PRAGMA integrity_check;' 2>/dev/null)" || die "restored SQLite open failed in $role"
    [[ "$result" == "ok" ]] || die "restored SQLite integrity failed in $role"
    sqlite_count=$((sqlite_count + 1))
    role_sqlite_count=$((role_sqlite_count + 1))
  done < <(find "$restored" -type f -print0)
  [[ "$kind" != "sqlite" || "$role_sqlite_count" -gt 0 ]] || die "required restored SQLite is absent from $role"
done
[[ "$sqlite_count" -eq "$expected_sqlite_count" ]] || die "restored SQLite count mismatch"

restored_protected_count="$(find "$scratch/protected" -mindepth 1 -maxdepth 1 -type d | wc -l | tr -d ' ')"
[[ "$restored_protected_count" -eq "${#SHINRAI_DESIGN_BACKUP_PROTECTED_FILES[@]}" ]] || \
  die "restored protected-file directory count mismatch"
[[ "$(find "$scratch/protected" -mindepth 1 -maxdepth 1 | wc -l | tr -d ' ')" -eq "$restored_protected_count" ]] || \
  die "restored protected-file root contains undeclared non-directory entries"
for row in "${SHINRAI_DESIGN_BACKUP_PROTECTED_FILES[@]}"; do
  IFS='|' read -r role _env_key _mode owner_policy <<<"$row"
  restored="$scratch/protected/$role"
  value="$restored/value"
  [[ -d "$restored" && ! -L "$restored" && -f "$value" && ! -L "$value" ]] || \
    die "restored protected file $role is missing or unsafe"
  [[ "$(find "$restored" -mindepth 1 -maxdepth 1 | wc -l | tr -d ' ')" -eq 1 ]] || \
    die "restored protected file $role contains undeclared entries"
  expected_bytes="$(manifest_value "protected\.${role}\.logical_bytes")"
  expected_mode="$(manifest_value "protected\.${role}\.mode")"
  expected_digest="$(manifest_value "protected\.${role}\.content_sha256")"
  expected_uid="$(manifest_value "protected\.${role}\.uid")"
  expected_gid="$(manifest_value "protected\.${role}\.gid")"
  expected_links="$(manifest_value "protected\.${role}\.links")"
  expected_owner_policy="$(manifest_value "protected\.${role}\.owner_policy")"
  actual_bytes="$(stat -c %s "$value" 2>/dev/null || stat -f %z "$value")"
  actual_mode="$(stat -c %a "$value" 2>/dev/null || stat -f %Lp "$value")"
  actual_uid="$(file_uid "$value")"; actual_gid="$(file_gid "$value")"; actual_links="$(file_links "$value")"
  actual_digest="$(sha256sum "$value" | awk '{print $1}')"
  [[ "$actual_bytes" == "$expected_bytes" ]] || die "logical byte count mismatch for protected file $role"
  [[ "$actual_mode" == "$expected_mode" ]] || die "mode mismatch for protected file $role"
  [[ "$actual_uid" == "$expected_uid" && "$actual_gid" == "$expected_gid" ]] || \
    die "ownership mismatch for protected file $role"
  [[ "$actual_digest" == "$expected_digest" ]] || die "content digest mismatch for protected file $role"
  [[ "$actual_links" == "$expected_links" && "$expected_links" == "1" \
     && "$expected_owner_policy" == "$owner_policy" ]] || die "custody mismatch for protected file $role"
  if [[ "$owner_policy" == "root-service" ]]; then
    [[ "$role" == "factory-cad-artifact-hmac-key" && "$actual_bytes" == "32" && "$actual_mode" == "400" \
       && "$actual_uid" == "$expected_authority_uid" && "$actual_gid" == "$expected_authority_gid" ]] || \
      die "restored Factory CAD artifact-integrity key custody is invalid"
  elif [[ "$owner_policy" == "factory-service" ]]; then
    case "$role" in
      factory-operator-password|factory-session-signing-key|factory-cad-approval-signing-key|factory-cad-bridge-token) ;;
      *) die "unexpected Factory-service recovery role" ;;
    esac
    if [[ "$TEST_MODE" == "1" ]]; then service_uid="$(id -u)"; service_gid="$expected_authority_gid"; else service_uid=1001; service_gid=1001; fi
    [[ "$actual_uid" == "$service_uid" && "$actual_gid" == "$service_gid" \
       && "$actual_mode" == "600" && "$actual_bytes" -gt 0 && "$actual_bytes" -le 65536 ]] || \
      die "restored Factory auth-secret custody is invalid for $role"
  fi
done


candidate_environment="$scratch/protected/candidate-env/value"
factory_environment="$scratch/protected/factory-environment/value"
for row in "${SHINRAI_DESIGN_BACKUP_PROTECTED_FILES[@]}"; do
  IFS='|' read -r role env_key _mode _owner_policy <<<"$row"
  [[ "$env_key" != "__candidate_env__" ]] || continue
  assert_protected_path_binding "$role" \
    "$(environment_path_value_exact "$candidate_environment" "$env_key")"
done
assert_protected_path_binding factory-cad-artifact-hmac-key \
  "$(environment_path_value_exact "$factory_environment" FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE)"

factory_auth_root="$(environment_path_value_exact "$factory_environment" FACTORY_AUTH_SECRETS_DIR)"
factory_secret_bindings=(
  "factory-operator-password|SHINRAI_FACTORY_OPERATOR_PASSWORD_FILE|operator-password"
  "factory-session-signing-key|SHINRAI_FACTORY_SESSION_SIGNING_KEY_FILE|session-signing-key"
  "factory-cad-approval-signing-key|SHINRAI_FACTORY_CAD_APPROVAL_SIGNING_KEY_FILE|cad-approval-signing-key"
  "factory-cad-bridge-token|SHINRAI_FACTORY_CAD_BRIDGE_TOKEN_FILE|platform-cad-bridge-token"
)
for binding in "${factory_secret_bindings[@]}"; do
  IFS='|' read -r role _env_key secret_name <<<"$binding"
  assert_protected_path_binding "$role" "$factory_auth_root/$secret_name"
done

log "PASS: generation $GENERATION_ID restored into fresh scratch; $sqlite_count SQLite databases, ${#SHINRAI_DESIGN_BACKUP_VOLUMES[@]} volume inventories, and ${#SHINRAI_DESIGN_BACKUP_PROTECTED_FILES[@]} protected files verified"
if [[ "$KEEP_SCRATCH" -eq 1 ]]; then
  log "scratch retained at $scratch"
fi
