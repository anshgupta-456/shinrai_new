#!/usr/bin/env bash
set -euo pipefail

readonly target_user="shinrai"
readonly target_uid="$(id -u "$target_user")"
readonly target_gid="$(id -g "$target_user")"
readonly writable_directories="${SHINRAI_EXTRACTION_WRITABLE_DIRS:-}"
readonly admitted_home="${HOME:-}"

[[ "$(id -u)" == "0" ]] || {
  echo "standalone extraction handoff must start as root" >&2
  exit 70
}
[[ "$target_uid" =~ ^[1-9][0-9]*$ && "$target_gid" =~ ^[1-9][0-9]*$ ]] || {
  echo "standalone extraction runtime account is invalid" >&2
  exit 70
}
(( $# > 0 )) || {
  echo "standalone extraction handoff requires a command" >&2
  exit 64
}

umask 077
IFS=: read -r -a directories <<<"$writable_directories"
(( ${#directories[@]} >= 1 && ${#directories[@]} <= 2 )) || {
  echo "standalone extraction writable directory count is invalid" >&2
  exit 66
}
if (( ${#directories[@]} == 2 )) && [[ "${directories[0]}" == "${directories[1]}" ]]; then
  echo "standalone extraction writable directory is duplicated" >&2
  exit 66
fi
for writable_directory in "${directories[@]}"; do
  case "$writable_directory" in
    /var/lib/shinrai-identity|/var/lib/shinrai-product|/run/shinrai-handoff) ;;
    *)
      echo "standalone extraction writable directory is not admitted" >&2
      exit 66
      ;;
  esac
  mkdir -p -- "$writable_directory"
  chown -RhP 0:0 -- "$writable_directory"
  chmod 0700 -- "$writable_directory"
  chown -RhP "$target_uid:$target_gid" -- "$writable_directory"
done

secret_directory=""
while IFS= read -r variable_name; do
  [[ "$variable_name" =~ ^SHINRAI_EXTRACTION_[A-Z0-9_]+_FILE$ ]] || continue
  source_path="${!variable_name}"
  [[ "$source_path" == /run/secrets/* ]] || continue
  [[ -f "$source_path" && ! -L "$source_path" ]] || {
    echo "${variable_name} must reference a regular secret file" >&2
    exit 66
  }
  canonical_source="$(readlink -f -- "$source_path")"
  [[ "$canonical_source" == /run/secrets/* ]] || {
    echo "${variable_name} resolves outside /run/secrets" >&2
    exit 66
  }
  if [[ -z "$secret_directory" ]]; then
    secret_directory="$(mktemp -d /tmp/shinrai-extraction-secrets.XXXXXXXXXX)"
    chmod 0700 "$secret_directory"
  fi
  destination_path="$secret_directory/$variable_name"
  cp -- "$canonical_source" "$destination_path"
  chmod 0400 "$destination_path"
  chown "$target_uid:$target_gid" "$destination_path"
  printf -v "$variable_name" '%s' "$destination_path"
  export "$variable_name"
done < <(compgen -e)

if [[ -n "$secret_directory" ]]; then
  chown "$target_uid:$target_gid" "$secret_directory"
fi
exec su-exec "$target_uid:$target_gid" env HOME="$admitted_home" "$@"
