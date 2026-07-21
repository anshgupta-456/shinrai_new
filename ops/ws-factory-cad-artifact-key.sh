#!/usr/bin/env bash
set -euo pipefail
umask 077

CANONICAL_KEY_PATH="/var/lib/shinrai/secrets/factory/cad-artifact-hmac-key"
TEST_MODE="${SHINRAI_FACTORY_CAD_ARTIFACT_KEY_TEST_MODE:-0}"

log() { printf '[factory-cad-artifact-key] %s\n' "$*"; }
die() { log "ERROR: $*" >&2; exit 1; }

if [[ "$TEST_MODE" == "1" ]]; then
  test_root="${SHINRAI_FACTORY_CAD_ARTIFACT_KEY_TEST_ROOT:-}"
  [[ "$test_root" == /tmp/* || "$test_root" == /private/tmp/* ]] || \
    die "test root must remain below /tmp"
  [[ -d "$test_root" && ! -L "$test_root" ]] || die "test root is missing or unsafe"
  custody_root="$test_root/shinrai"
  key_path="$custody_root/secrets/factory/cad-artifact-hmac-key"
  expected_uid="$(id -u)"
  expected_gid="$(stat -c %g "$test_root" 2>/dev/null || stat -f %g "$test_root")"
else
  custody_root="/var/lib/shinrai"
  key_path="$CANONICAL_KEY_PATH"
  expected_uid=0
  expected_gid=0
  command -v sudo >/dev/null || die "sudo is required"
  sudo -n true >/dev/null || die "passwordless sudo is required"
fi

as_root() {
  if [[ "$TEST_MODE" == "1" ]]; then
    "$@"
  else
    sudo -n "$@"
  fi
}

metadata() {
  local value
  if value="$(as_root stat -c '%u|%g|%a|%s|%h' -- "$1" 2>/dev/null)"; then
    printf '%s' "$value"
  else
    as_root stat -f '%u|%g|%Lp|%z|%l' "$1"
  fi
}

validate_directory() {
  local path="$1" data uid gid mode _size _links
  as_root test -d "$path" || die "custody directory is missing: $path"
  as_root test ! -L "$path" || die "custody directory must not be a symlink: $path"
  data="$(metadata "$path")" || die "custody directory metadata is unreadable: $path"
  IFS='|' read -r uid gid mode _size _links <<<"$data"
  [[ "$uid" == "$expected_uid" && "$gid" == "$expected_gid" && "$mode" == "700" ]] || \
    die "custody directory must be owned by its root authority and mode 0700: $path"
}

ensure_directory_once() {
  local path="$1" parent
  if as_root test -e "$path" || as_root test -L "$path"; then
    validate_directory "$path"
    return
  fi
  parent="$(dirname "$path")"
  as_root test -d "$parent" || die "custody parent is missing: $parent"
  as_root test ! -L "$parent" || die "custody parent must not be a symlink: $parent"
  as_root mkdir -m 0700 -- "$path" || die "could not create custody directory: $path"
  validate_directory "$path"
}

validate_key() {
  local data uid gid mode size links directory filesystem_type
  for directory in "$custody_root" "$custody_root/secrets" "$custody_root/secrets/factory"; do
    validate_directory "$directory"
  done
  as_root test -f "$key_path" || die "CAD artifact-integrity key is missing"
  as_root test ! -L "$key_path" || die "CAD artifact-integrity key must not be a symlink"
  data="$(metadata "$key_path")" || die "CAD artifact-integrity key metadata is unreadable"
  IFS='|' read -r uid gid mode size links <<<"$data"
  [[ "$uid" == "$expected_uid" && "$gid" == "$expected_gid" && "$mode" == "400" && \
     "$size" == "32" && "$links" == "1" ]] || \
    die "CAD artifact-integrity key must be root:root mode 0400, exactly 32 bytes, with one hard link"
  if [[ "$TEST_MODE" != "1" ]]; then
    command -v findmnt >/dev/null 2>&1 || die "findmnt is required to verify CAD authority storage"
    filesystem_type="$(as_root findmnt -n -o FSTYPE -T "$key_path")" || \
      die "CAD artifact-integrity key filesystem is unreadable"
    [[ "$filesystem_type" == "ext4" ]] || \
      die "CAD artifact-integrity key must remain on WSL ext4, not $filesystem_type"
  fi
}

provision() {
  local filesystem_root
  if as_root test -e "$key_path" || as_root test -L "$key_path"; then
    validate_key
    log "key already exists and is valid; left unchanged"
    return
  fi

  if [[ "$TEST_MODE" == "1" ]]; then
    filesystem_root="$test_root"
  else
    filesystem_root="/var/lib"
  fi
  as_root test -d "$filesystem_root" || die "custody filesystem root is missing: $filesystem_root"
  as_root test ! -L "$filesystem_root" || die "custody filesystem root must not be a symlink"
  ensure_directory_once "$custody_root"
  ensure_directory_once "$custody_root/secrets"
  ensure_directory_once "$custody_root/secrets/factory"

  as_root python3 - "$key_path" <<'PY' || \
    die "exclusive CAD artifact-integrity key creation failed; inspect the target without overwriting it"
import os
import sys

path = sys.argv[1]
flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
if hasattr(os, "O_NOFOLLOW"):
    flags |= os.O_NOFOLLOW
descriptor = os.open(path, flags, 0o400)
try:
    remaining = memoryview(os.urandom(32))
    while remaining:
        written = os.write(descriptor, remaining)
        if written <= 0:
            raise OSError("short write")
        remaining = remaining[written:]
    os.fchmod(descriptor, 0o400)
    os.fsync(descriptor)
finally:
    os.close(descriptor)
directory = os.open(os.path.dirname(path), os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
try:
    os.fsync(directory)
finally:
    os.close(directory)
PY
  validate_key
  log "provisioned one non-rotating CAD artifact-integrity key"
}

case "${1:-}" in
  provision)
    [[ "$#" -eq 1 ]] || die "usage: $0 provision|verify"
    provision
    ;;
  verify)
    [[ "$#" -eq 1 ]] || die "usage: $0 provision|verify"
    validate_key
    log "CAD artifact-integrity key custody is valid"
    ;;
  *)
    die "usage: $0 provision|verify"
    ;;
esac
