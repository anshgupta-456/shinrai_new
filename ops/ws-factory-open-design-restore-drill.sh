#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

REPO="${SHINRAI_REPO:-/home/dev/projects/shinrai-ws}"
STAGE_DIR="${FACTORY_OPEN_DESIGN_BACKUP_DIR:-/var/lib/shinrai-backups/factory-open-design}"
GENERATIONS_DIR="$STAGE_DIR/generations"
SCRATCH_PARENT="${FACTORY_OPEN_DESIGN_RESTORE_SCRATCH_ROOT:-/var/lib/shinrai-backups/factory-open-design-restore}"
CAD_VERIFIER="$REPO/ops/lib/verify-factory-cad-backup.mjs"
TEST_MODE="${SHINRAI_FACTORY_BACKUP_TEST_MODE:-0}"
CANONICAL_CAD_HMAC_HOST_PATH=/var/lib/shinrai/secrets/factory/cad-artifact-hmac-key
KEEP_SCRATCH=0
GENERATION_ID=""

log() { printf '[factory-open-design-restore-drill] %s\n' "$*"; }
die() { log "ERROR: $*" >&2; exit 1; }

stat_value() {
  local linux_format="$1" bsd_format="$2" path="$3" value
  if value="$(stat -c "$linux_format" "$path" 2>/dev/null)"; then printf '%s' "$value"
  else stat -f "$bsd_format" "$path"; fi
}
file_uid() { stat_value '%u' '%u' "$1"; }
file_gid() { stat_value '%g' '%g' "$1"; }
file_mode() { stat_value '%a' '%Lp' "$1"; }
file_size() { stat_value '%s' '%z' "$1"; }
file_links() { stat_value '%h' '%l' "$1"; }

while [[ "$#" -gt 0 ]]; do
  case "$1" in
    --generation)
      [[ "$#" -ge 2 ]] || die "--generation requires an ID"
      GENERATION_ID="$2"
      shift 2
      ;;
    --keep-scratch) KEEP_SCRATCH=1; shift ;;
    *) die "usage: $0 [--generation ID] [--keep-scratch]" ;;
  esac
done

if [[ "$TEST_MODE" != "1" && "$(id -u)" -ne 0 ]]; then
  command -v sudo >/dev/null 2>&1 || die "sudo is required for root-only Factory restore custody"
  restore_args=()
  [[ -z "$GENERATION_ID" ]] || restore_args+=(--generation "$GENERATION_ID")
  [[ "$KEEP_SCRATCH" -eq 0 ]] || restore_args+=(--keep-scratch)
  exec sudo -n env SHINRAI_REPO="$REPO" FACTORY_OPEN_DESIGN_BACKUP_DIR="$STAGE_DIR" \
    FACTORY_OPEN_DESIGN_RESTORE_SCRATCH_ROOT="$SCRATCH_PARENT" "$0" "${restore_args[@]}"
fi

for command_name in tar sqlite3 sha256sum node find stat od realpath; do
  command -v "$command_name" >/dev/null 2>&1 || die "missing command: $command_name"
done
[[ -f "$CAD_VERIFIER" && ! -L "$CAD_VERIFIER" ]] || die "CAD recovery verifier is missing or unsafe"
if [[ "$TEST_MODE" == "1" ]]; then
  expected_uid="$(id -u)"; expected_gid="$(file_gid "$STAGE_DIR")"
  case "$(realpath "$STAGE_DIR")" in /tmp/*|/private/tmp/*) ;; *) die "test backup stage must remain under a temporary root" ;; esac
else
  [[ "$STAGE_DIR" == "/var/lib/shinrai-backups/factory-open-design" ]] || die "production backup stage is not canonical"
  [[ "$SCRATCH_PARENT" == "/var/lib/shinrai-backups/factory-open-design-restore" ]] || die "production restore scratch is not canonical"
  expected_uid=0; expected_gid=0
fi
[[ -d "$STAGE_DIR" && ! -L "$STAGE_DIR" \
   && "$(file_uid "$STAGE_DIR")" == "$expected_uid" \
   && "$(file_gid "$STAGE_DIR")" == "$expected_gid" \
   && "$(file_mode "$STAGE_DIR")" == "700" ]] || die "Factory backup stage custody is invalid"
[[ -d "$GENERATIONS_DIR" && ! -L "$GENERATIONS_DIR" \
   && "$(file_uid "$GENERATIONS_DIR")" == "$expected_uid" \
   && "$(file_gid "$GENERATIONS_DIR")" == "$expected_gid" \
   && "$(file_mode "$GENERATIONS_DIR")" == "700" ]] || die "Factory generation-root custody is invalid"
stage_real="$(realpath "$STAGE_DIR")"
if [[ -z "$GENERATION_ID" ]]; then
  latest="$STAGE_DIR/LATEST"
  [[ -f "$latest" && ! -L "$latest" \
     && "$(file_uid "$latest")" == "$expected_uid" \
     && "$(file_gid "$latest")" == "$expected_gid" \
     && "$(file_mode "$latest")" == "400" \
     && "$(file_links "$latest")" == "1" \
     && "$(wc -l <"$latest" | tr -d ' ')" == "1" ]] || die "Factory LATEST pointer custody is invalid"
  IFS= read -r GENERATION_ID <"$latest"
fi
[[ "$GENERATION_ID" =~ ^[0-9]{8}T[0-9]{6}Z-[0-9]+$ ]] || die "Factory generation ID is invalid"
generation="$GENERATIONS_DIR/$GENERATION_ID"
[[ -d "$generation" && ! -L "$generation" \
   && "$(realpath "$generation")" == "$stage_real/generations/$GENERATION_ID" \
   && "$(file_uid "$generation")" == "$expected_uid" \
   && "$(file_gid "$generation")" == "$expected_gid" \
   && "$(file_mode "$generation")" == "700" ]] || die "Factory backup generation custody is invalid"
ARCHIVE="$generation/data.tar.gz"
MANIFEST="$generation/manifest.txt"
for generation_file in "$ARCHIVE" "$MANIFEST"; do
  [[ -f "$generation_file" && ! -L "$generation_file" \
     && "$(file_uid "$generation_file")" == "$expected_uid" \
     && "$(file_gid "$generation_file")" == "$expected_gid" \
     && "$(file_mode "$generation_file")" == "400" \
     && "$(file_links "$generation_file")" == "1" ]] || die "Factory generation file custody is invalid"
done

manifest_value() {
  local key="$1" count line
  count="$(grep -Ec "^${key}=" "$MANIFEST" || true)"
  [[ "$count" -eq 1 ]] || die "manifest key $key must occur exactly once"
  line="$(grep -E "^${key}=" "$MANIFEST")"
  printf '%s' "${line#*=}"
}

environment_path_value_exact() {
  local key="$1" source="$2" count line value
  count="$(grep -Ec "^${key}=" "$source" || true)"
  [[ "$count" -eq 1 ]] || die "restored Factory environment must declare $key exactly once"
  line="$(grep -E "^${key}=" "$source")"
  value="${line#*=}"
  [[ "$value" == /* && "$value" != *$'\n'* && "$value" != *$'\r'* ]] || \
    die "restored Factory environment $key must be one safe absolute path"
  case "$value" in *'/../'*|*/..|*'/./'*|*/.|*'//'*) die "restored Factory environment $key contains an unsafe path" ;; esac
  printf '%s' "$value"
}

[[ "$(manifest_value schema_version)" == "3" ]] || die "Factory backup schema mismatch"
[[ "$(manifest_value generation_id)" == "$GENERATION_ID" \
   && "$(manifest_value archive_file)" == "data.tar.gz" ]] || die "Factory generation manifest binding is invalid"
[[ "$(wc -l <"$MANIFEST" | tr -d ' ')" == "72" ]] || die "Factory backup manifest has undeclared fields"
expected_digest="$(manifest_value archive_sha256)"
[[ "$expected_digest" =~ ^[a-f0-9]{64}$ ]] || die "Factory archive digest is invalid"
[[ "$(sha256sum "$ARCHIVE" | awk '{print $1}')" == "$expected_digest" ]] || die "Factory archive digest mismatch"
[[ "$(manifest_value cad_store_relative_path)" == "open-design/factory-cad-artifacts" \
   && "$(manifest_value cad_authority_relative_path)" == "authority/cad-artifact-hmac-key" \
   && "$(manifest_value cad_authority_mode)" == "400" \
   && "$(manifest_value cad_authority_bytes)" == "32" \
   && "$(manifest_value cad_authority_links)" == "1" \
   && "$(manifest_value cad_authentication)" == "pass" \
   && "$(manifest_value cad_nonmutation)" == "pass" ]] || die "Factory CAD recovery manifest is invalid"
for key in cad_projects cad_generations cad_artifact_bytes; do
  [[ "$(manifest_value "$key")" =~ ^[0-9]+$ ]] || die "Factory CAD inventory field is invalid: $key"
done

if [[ ! -e "$SCRATCH_PARENT" && ! -L "$SCRATCH_PARENT" ]]; then install -d -m 0700 "$SCRATCH_PARENT"; fi
if [[ "$TEST_MODE" == "1" ]]; then
  case "$(realpath "$SCRATCH_PARENT")" in /tmp/*|/private/tmp/*) ;; *) die "test restore scratch must remain under a temporary root" ;; esac
fi
expected_open_design_uid=1001
expected_open_design_gid=1001
expected_mail_uid=1001
expected_mail_gid=1001
expected_auth_uid=1001
expected_auth_gid=1001
expected_gbrain_uid=10001
expected_gbrain_gid=10001
if [[ "$TEST_MODE" == "1" ]]; then
  expected_open_design_uid="$expected_uid"
  expected_open_design_gid="$expected_gid"
  expected_mail_uid="$expected_uid"
  expected_mail_gid="$expected_gid"
  expected_auth_uid="$expected_uid"
  expected_auth_gid="$expected_gid"
  expected_gbrain_uid="$expected_uid"
  expected_gbrain_gid="$expected_gid"
fi
environment_uid="$(id -u dev 2>/dev/null || printf '1000')"
environment_gid="$(id -g dev 2>/dev/null || printf '1000')"
auth_secret_uid=1001
auth_secret_gid=1001
if [[ "$TEST_MODE" == "1" ]]; then
  environment_uid="$expected_uid"; environment_gid="$expected_gid"
  auth_secret_uid="$expected_uid"; auth_secret_gid="$expected_gid"
fi
[[ "$(manifest_value open_design_uid)" == "$expected_open_design_uid" \
   && "$(manifest_value open_design_gid)" == "$expected_open_design_gid" \
   && "$(manifest_value mail_uid)" == "$expected_mail_uid" \
   && "$(manifest_value mail_gid)" == "$expected_mail_gid" \
   && "$(manifest_value auth_uid)" == "$expected_auth_uid" \
   && "$(manifest_value auth_gid)" == "$expected_auth_gid" \
   && "$(manifest_value gbrain_uid)" == "$expected_gbrain_uid" \
   && "$(manifest_value gbrain_gid)" == "$expected_gbrain_gid" ]] || die "Factory service-owner recovery contract is invalid"
environment_bytes="$(manifest_value environment_bytes)"
[[ "$(manifest_value environment_relative_path)" == "protected/factory-environment/value" \
   && "$(manifest_value environment_uid)" == "$environment_uid" \
   && "$(manifest_value environment_gid)" == "$environment_gid" \
   && "$(manifest_value environment_mode)" == "600" \
   && "$environment_bytes" =~ ^[1-9][0-9]*$ && "$environment_bytes" -le 65536 \
   && "$(manifest_value environment_links)" == "1" ]] || die "Factory environment recovery contract is invalid"
[[ "$(manifest_value auth_secrets_relative_path)" == "protected/factory-auth-secrets" \
   && "$(manifest_value auth_secrets_uid)" == "$auth_secret_uid" \
   && "$(manifest_value auth_secrets_gid)" == "$auth_secret_gid" \
   && "$(manifest_value auth_secrets_mode)" == "700" ]] || die "Factory auth-secret directory recovery contract is invalid"
auth_secret_names=(operator-password session-signing-key cad-approval-signing-key platform-cad-bridge-token)
for secret_name in "${auth_secret_names[@]}"; do
  manifest_name="${secret_name//-/_}"
  secret_bytes="$(manifest_value "${manifest_name}_bytes")"
  [[ "$(manifest_value "${manifest_name}_relative_path")" == "protected/factory-auth-secrets/$secret_name" \
     && "$(manifest_value "${manifest_name}_uid")" == "$auth_secret_uid" \
     && "$(manifest_value "${manifest_name}_gid")" == "$auth_secret_gid" \
     && "$(manifest_value "${manifest_name}_mode")" == "600" \
     && "$secret_bytes" =~ ^[1-9][0-9]*$ && "$secret_bytes" -le 65536 \
     && "$(manifest_value "${manifest_name}_links")" == "1" ]] || \
    die "Factory auth-secret recovery contract is invalid: $secret_name"
done
if [[ -e "$SCRATCH_PARENT" || -L "$SCRATCH_PARENT" ]]; then
  [[ -d "$SCRATCH_PARENT" && ! -L "$SCRATCH_PARENT" ]] || die "restore scratch parent is unsafe"
  [[ "$(file_uid "$SCRATCH_PARENT")" == "$expected_uid" \
     && "$(file_gid "$SCRATCH_PARENT")" == "$expected_gid" \
     && "$(file_mode "$SCRATCH_PARENT")" == "700" ]] || die "restore scratch custody is invalid"
else
  install -d -m 0700 "$SCRATCH_PARENT"
fi
scratch="$(mktemp -d "$SCRATCH_PARENT/drill.XXXXXXXX")"
cleanup() {
  local status=$?
  if [[ "$KEEP_SCRATCH" -eq 0 && -d "$scratch" ]]; then find "$scratch" -depth -delete 2>/dev/null || true; fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

member_count=0
while IFS= read -r member; do
  [[ -n "$member" && "$member" != *$'\r'* && "$member" != /* \
     && "$member" != ../* && "$member" != */../* && "$member" != */.. ]] || die "Factory archive member escapes scratch"
  normalized="${member#./}"; normalized="${normalized%/}"
  case "$normalized" in
    ""|open-design|open-design/*|authority|authority/*|mail-intake|mail-intake/*|auth|auth/*|gbrain|gbrain/*|protected|protected/*|mail-orphans.json) ;;
    *) die "Factory archive contains an undeclared recovery root" ;;
  esac
  member_count=$((member_count + 1))
done < <(tar -tzf "$ARCHIVE")
[[ "$member_count" -gt 0 ]] || die "Factory archive is empty"
while IFS= read -r listing; do case "${listing:0:1}" in -|d) ;; *) die "Factory archive contains a link or special-file member" ;; esac; done < <(tar -tvzf "$ARCHIVE")

if [[ "$TEST_MODE" == "1" ]]; then
  tar --no-same-owner -xpzf "$ARCHIVE" -C "$scratch"
else
  tar --same-owner --same-permissions --numeric-owner -xpzf "$ARCHIVE" -C "$scratch"
fi
authority="$scratch/authority/cad-artifact-hmac-key"
store="$scratch/open-design/factory-cad-artifacts"
[[ -f "$authority" && ! -L "$authority" && -d "$store" && ! -L "$store" ]] || die "restored CAD authority/store pair is missing or unsafe"
authority_metadata="$(file_uid "$authority")|$(file_gid "$authority")|$(file_mode "$authority")|$(file_size "$authority")|$(file_links "$authority")"
[[ "$authority_metadata" == "$expected_uid|$expected_gid|400|32|1" ]] || die "restored CAD authority custody is invalid"
cad_inventory="$(node "$CAD_VERIFIER" "$store" "$authority")" || die "restored client cannot authenticate old Factory CAD bytes"
IFS='|' read -r cad_projects cad_generations cad_bytes <<<"$cad_inventory"
[[ "$cad_projects" == "$(manifest_value cad_projects)" \
   && "$cad_generations" == "$(manifest_value cad_generations)" \
   && "$cad_bytes" == "$(manifest_value cad_artifact_bytes)" ]] || die "restored CAD inventory differs from its manifest"

assert_service_tree_writable() {
  local role="$1" tree="$2" service_uid="$3" service_gid="$4" mode readonly_file relative_path
  [[ -d "$tree" && ! -L "$tree" ]] || die "restored $role tree is missing or unsafe"
  [[ "$(file_uid "$tree")" == "$service_uid" ]] || die "restored $role tree is not owned by service uid $service_uid"
  [[ "$(file_gid "$tree")" == "$service_gid" ]] || die "restored $role tree is not owned by service gid $service_gid"
  mode="$(file_mode "$tree")"
  [[ $((8#$mode & 8#200)) -ne 0 ]] || die "restored $role tree is not writable by service uid $service_uid"
  [[ -z "$(find "$tree" -xdev \( -type d -o -type f \) ! -uid "$service_uid" -print -quit)" ]] || \
    die "restored $role tree contains entries outside service uid $service_uid custody"
  [[ -z "$(find "$tree" -xdev \( -type d -o -type f \) ! -gid "$service_gid" -print -quit)" ]] || \
    die "restored $role tree contains entries outside service gid $service_gid custody"
  while IFS= read -r -d '' readonly_file; do
    relative_path="${readonly_file#"$tree"/}"
    mode="$(file_mode "$readonly_file")"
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
    mode="$(file_mode "$readonly_file")"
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

assert_service_tree_writable open-design "$scratch/open-design" "$expected_open_design_uid" "$expected_open_design_gid"
assert_service_tree_writable mail "$scratch/mail-intake" "$expected_mail_uid" "$expected_mail_gid"
assert_service_tree_writable auth "$scratch/auth" "$expected_auth_uid" "$expected_auth_gid"
assert_service_tree_writable gbrain "$scratch/gbrain" "$expected_gbrain_uid" "$expected_gbrain_gid"

protected="$scratch/protected"
[[ -d "$protected" && ! -L "$protected" \
   && "$(find "$protected" -mindepth 1 -maxdepth 1 | wc -l | tr -d ' ')" == "2" ]] || \
  die "restored protected recovery root is invalid"
restored_environment="$protected/factory-environment/value"
[[ -f "$restored_environment" && ! -L "$restored_environment" \
   && "$(file_uid "$restored_environment")" == "$environment_uid" \
   && "$(file_gid "$restored_environment")" == "$environment_gid" \
   && "$(file_mode "$restored_environment")" == "600" \
   && "$(file_size "$restored_environment")" == "$environment_bytes" \
   && "$(file_links "$restored_environment")" == "1" \
   && "$(find "$protected/factory-environment" -mindepth 1 -maxdepth 1 | wc -l | tr -d ' ')" == "1" ]] || \
  die "restored Factory environment custody is invalid"
[[ "$(environment_path_value_exact FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE "$restored_environment")" == \
   "$CANONICAL_CAD_HMAC_HOST_PATH" ]] || \
  die "restored Factory environment is not bound to the canonical CAD artifact-integrity authority"
environment_path_value_exact FACTORY_AUTH_SECRETS_DIR "$restored_environment" >/dev/null
restored_auth_dir="$protected/factory-auth-secrets"
[[ -d "$restored_auth_dir" && ! -L "$restored_auth_dir" \
   && "$(file_uid "$restored_auth_dir")" == "$auth_secret_uid" \
   && "$(file_gid "$restored_auth_dir")" == "$auth_secret_gid" \
   && "$(file_mode "$restored_auth_dir")" == "700" \
   && "$(find "$restored_auth_dir" -mindepth 1 -maxdepth 1 | wc -l | tr -d ' ')" == "4" ]] || \
  die "restored Factory auth-secret directory custody is invalid"
for secret_name in "${auth_secret_names[@]}"; do
  manifest_name="${secret_name//-/_}"
  restored_secret="$restored_auth_dir/$secret_name"
  [[ -f "$restored_secret" && ! -L "$restored_secret" \
     && "$(file_uid "$restored_secret")" == "$auth_secret_uid" \
     && "$(file_gid "$restored_secret")" == "$auth_secret_gid" \
     && "$(file_mode "$restored_secret")" == "600" \
     && "$(file_size "$restored_secret")" == "$(manifest_value "${manifest_name}_bytes")" \
     && "$(file_links "$restored_secret")" == "1" ]] || \
    die "restored Factory auth secret custody is invalid: $secret_name"
done

sqlite_count=0
while IFS= read -r -d '' file; do
  magic="$(od -An -tx1 -N16 "$file" 2>/dev/null | tr -d ' \n')"
  [[ "$magic" == "53514c69746520666f726d6174203300" ]] || continue
  [[ "$(sqlite3 -readonly "$file" 'PRAGMA integrity_check;' 2>/dev/null)" == "ok" ]] || die "restored Factory SQLite integrity failed"
  sqlite_count=$((sqlite_count + 1))
done < <(find "$scratch" -type f -print0)
[[ "$sqlite_count" -gt 0 ]] || die "restored Factory snapshot contains no SQLite database"

log "PASS: fresh scratch restored $cad_projects authenticated CAD projects, $cad_generations generations, and $sqlite_count SQLite databases"
if [[ "$KEEP_SCRATCH" -eq 1 ]]; then log "scratch retained under root-only recovery custody"; fi
