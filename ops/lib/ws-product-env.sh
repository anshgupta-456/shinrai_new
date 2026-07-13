#!/usr/bin/env bash
# Shared security helpers for ws-product-deploy.sh and its contract tests.

shinrai_stat_owner() {
  stat -c '%u' -- "$1" 2>/dev/null || stat -f '%u' -- "$1"
}

shinrai_stat_mode() {
  stat -c '%a' -- "$1" 2>/dev/null || stat -f '%Lp' -- "$1"
}

shinrai_stat_size() {
  stat -c '%s' -- "$1" 2>/dev/null || stat -f '%z' -- "$1"
}

shinrai_private_file_error() {
  printf '[ws-product-env] ERROR: %s\n' "$*" >&2
  return 1
}

shinrai_validate_trusted_parents() {
  local path="${1:?path required}"
  local label="${2:?label required}"
  local current canonical owner mode mode_value
  current="$(dirname -- "$path")"

  while :; do
    [[ -d "$current" ]] || shinrai_private_file_error "$label parent is not a directory: $current" || return 1
    canonical="$(cd -P -- "$current" && pwd -P)" || return 1
    if [[ "$canonical" != "$current" ]]; then
      shinrai_private_file_error "$label path must not traverse a symlink or non-canonical parent: $current" || return 1
    fi
    owner="$(shinrai_stat_owner "$current")" || return 1
    if [[ "$owner" != "$(id -u)" && "$owner" != "0" ]]; then
      shinrai_private_file_error "$label parent has an untrusted owner: $current" || return 1
    fi
    mode="$(shinrai_stat_mode "$current")" || return 1
    mode_value=$((8#$mode))
    if (( (mode_value & 8#022) != 0 )); then
      shinrai_private_file_error "$label parent is group/other writable: $current" || return 1
    fi
    [[ "$current" == "/" ]] && break
    current="$(dirname -- "$current")"
  done
}

shinrai_validate_private_file() {
  local path="${1:?path required}"
  local label="${2:?label required}"
  local min_size="${3:?minimum size required}"
  local max_size="${4:?maximum size required}"
  local owner mode size

  [[ "$path" == /* ]] || shinrai_private_file_error "$label path must be absolute" || return 1
  [[ -e "$path" ]] || shinrai_private_file_error "$label is missing: $path" || return 1
  [[ ! -L "$path" ]] || shinrai_private_file_error "$label must not be a symlink: $path" || return 1
  [[ -f "$path" ]] || shinrai_private_file_error "$label must be a regular file: $path" || return 1

  owner="$(shinrai_stat_owner "$path")" || return 1
  [[ "$owner" == "$(id -u)" ]] || shinrai_private_file_error "$label must be owned by the current operator" || return 1
  mode="$(shinrai_stat_mode "$path")" || return 1
  [[ "$mode" == "600" ]] || shinrai_private_file_error "$label mode must be exactly 0600" || return 1
  size="$(shinrai_stat_size "$path")" || return 1
  if (( size < min_size || size > max_size )); then
    shinrai_private_file_error "$label size must be between ${min_size} and ${max_size} bytes" || return 1
  fi
  shinrai_validate_trusted_parents "$path" "$label"
}

shinrai_validate_product_env() {
  shinrai_validate_private_file "${1:?product env path required}" "product env" 1 65536
}

shinrai_validate_bootstrap_secret() {
  shinrai_validate_private_file "${1:?bootstrap secret path required}" "operator bootstrap secret" 32 256
}

shinrai_sensitive_variable_name() {
  case "${1:-}" in
    RUNTIME_KEY_*|SHINRAI_MOAT_SECRET|SHINRAI_RUNTIME_SERVICE_KEY|SUPABASE_JWT_SECRET|\
    *OAUTH*|*MAIL*|*IMAP*|*SMTP*|*TUNNEL*|*JWT*|*BOOTSTRAP*) return 0 ;;
    *) return 1 ;;
  esac
}

shinrai_collect_sensitive_variable_names() {
  local env_file="${1:-}"
  local line name
  SHINRAI_SENSITIVE_VARIABLE_NAMES=(
    SHINRAI_MOAT_SECRET
    SHINRAI_RUNTIME_SERVICE_KEY
    SUPABASE_JWT_SECRET
    SHINRAI_OPERATOR_BOOTSTRAP_EMAIL
    SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD
    SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE
    "${!RUNTIME_KEY_@}"
    "${!SHINRAI_OAUTH_@}"
    "${!SHINRAI_EMAIL_@}"
    "${!SHINRAI_MAIL_@}"
    "${!SHINRAI_IMAP_@}"
    "${!SHINRAI_SMTP_@}"
    "${!SHINRAI_GMAIL_@}"
    "${!SHINRAI_TUNNEL_@}"
    "${!SHINRAI_JWT_@}"
    "${!GOOGLE_OAUTH_@}"
    "${!OAUTH_@}"
    "${!EMAIL_@}"
    "${!IMAP_@}"
    "${!SMTP_@}"
    "${!MAIL_@}"
    "${!GMAIL_@}"
    "${!MICROSOFT_@}"
    "${!CLOUDFLARE_@}"
    "${!CLOUDFLARED_@}"
    "${!JWT_@}"
    "${!SHINRAI_OPERATOR_BOOTSTRAP_@}"
  )

  if [[ -n "$env_file" && -f "$env_file" ]]; then
    while IFS= read -r line || [[ -n "$line" ]]; do
      name="${line%%=*}"
      name="${name#"${name%%[![:space:]]*}"}"
      name="${name#export }"
      name="${name%"${name##*[![:space:]]}"}"
      if [[ "$name" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] && shinrai_sensitive_variable_name "$name"; then
        SHINRAI_SENSITIVE_VARIABLE_NAMES+=("$name")
      fi
    done < "$env_file"
  fi
}

# product.env is the sole credential authority. Remove recognized ambient
# values first so a missing file assignment cannot silently inherit a caller's
# secret and bypass persistence or custody checks.
shinrai_clear_sensitive_variables() {
  local env_file="${1:-}"
  local name

  shinrai_collect_sensitive_variable_names "$env_file"
  for name in "${SHINRAI_SENSITIVE_VARIABLE_NAMES[@]}"; do
    [[ -n "$name" && "$name" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue
    unset -v "$name" 2>/dev/null || true
  done
}

# A value written with `export` in product.env gains an export bit after
# `source`; clear that bit before any child can inherit it.
shinrai_unexport_sensitive_variables() {
  local env_file="${1:-}"
  local name

  shinrai_collect_sensitive_variable_names "$env_file"
  for name in "${SHINRAI_SENSITIVE_VARIABLE_NAMES[@]}"; do
    [[ -n "$name" && "$name" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue
    export -n "${name?}" 2>/dev/null || true
  done
}

# Validate and load the one operator-owned Core contract. Callers may use the
# loaded shell variables, but none of the sensitive values remain exported.
shinrai_load_core_compose_contract() {
  local env_file="${1:?product env path required}"

  shinrai_validate_product_env "$env_file" || return 1
  shinrai_clear_sensitive_variables "$env_file"
  # shellcheck disable=SC1090
  source "$env_file"
  [[ -n "${SHINRAI_OPERATOR_BOOTSTRAP_EMAIL:-}" ]] \
    || shinrai_private_file_error "SHINRAI_OPERATOR_BOOTSTRAP_EMAIL is required" || return 1
  [[ -n "${SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE:-}" ]] \
    || shinrai_private_file_error "SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE is required" || return 1
  shinrai_validate_bootstrap_secret "$SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE" || return 1
  shinrai_unexport_sensitive_variables "$env_file"
}

# Replace one dotenv assignment atomically without putting the value in a child
# argv or environment. The caller must already have validated the file.
shinrai_upsert_env_value() {
  local env_file="${1:?product env path required}"
  local name="${2:?variable name required}"
  local value="${3-}"
  local tmp="${env_file}.tmp.$$"
  local line replaced=0

  [[ "$name" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] \
    || shinrai_private_file_error "invalid dotenv variable name: $name" || return 1
  [[ "$value" != *$'\n'* && "$value" != *$'\r'* ]] \
    || shinrai_private_file_error "$name must be a single-line value" || return 1
  shinrai_validate_product_env "$env_file" || return 1
  [[ ! -e "$tmp" && ! -L "$tmp" ]] \
    || shinrai_private_file_error "temporary dotenv path already exists: $tmp" || return 1

  umask 077
  : > "$tmp"
  while IFS= read -r line || [[ -n "$line" ]]; do
    if [[ "$line" == "$name="* ]]; then
      if (( replaced == 0 )); then
        printf '%s=%s\n' "$name" "$value" >> "$tmp"
        replaced=1
      fi
    else
      printf '%s\n' "$line" >> "$tmp"
    fi
  done < "$env_file"
  if (( replaced == 0 )); then
    printf '%s=%s\n' "$name" "$value" >> "$tmp"
  fi
  chmod 600 "$tmp"
  mv -f -- "$tmp" "$env_file"
  shinrai_validate_product_env "$env_file"
}

shinrai_build_compose_child_env() {
  SHINRAI_COMPOSE_CHILD_ENV=(
    "HOME=${HOME:?HOME required}"
    "PATH=${PATH:-/usr/local/bin:/usr/bin:/bin}"
    "LANG=${LANG:-C.UTF-8}"
  )
  if [[ -n "${DOCKER_HOST:-}" ]]; then
    SHINRAI_COMPOSE_CHILD_ENV+=("DOCKER_HOST=${DOCKER_HOST}")
  fi
  if [[ -n "${DOCKER_CONTEXT:-}" ]]; then
    SHINRAI_COMPOSE_CHILD_ENV+=("DOCKER_CONTEXT=${DOCKER_CONTEXT}")
  fi
  if [[ -n "${DOCKER_CONFIG:-}" ]]; then
    SHINRAI_COMPOSE_CHILD_ENV+=("DOCKER_CONFIG=${DOCKER_CONFIG}")
  fi
}

# Every Core build/recreate enters Compose here. Validation is repeated directly
# before execution, and Compose starts from an empty environment; only the
# protected env-file path supplies Core credentials.
shinrai_core_compose() {
  local env_file="${1:?product env path required}"
  local compose_file="${2:?compose file path required}"
  shift 2

  shinrai_load_core_compose_contract "$env_file" || return 1
  shinrai_build_compose_child_env
  env -i "${SHINRAI_COMPOSE_CHILD_ENV[@]}" \
    "CLOUDFLARED_CREDENTIALS_FILE=${CLOUDFLARED_CREDENTIALS_FILE:-/home/dev/.shinrai/cloudflared-credentials.json}" \
    docker compose --env-file "$env_file" -f "$compose_file" "$@"
}

# Clean delegation environment for wrappers that hand control to resync. The
# values below are paths or runtime topology settings, never credentials.
shinrai_build_runtime_control_env() {
  local repo="${1:?repo path required}"
  local env_file="${2:?product env path required}"
  local runtime_root="${3:?runtime root required}"
  local hermes_venv="${4:?hermes venv required}"
  local bind_host="${5:-}"

  SHINRAI_RUNTIME_CONTROL_ENV=(
    "HOME=${HOME:?HOME required}"
    "PATH=${PATH:-/usr/local/bin:/usr/bin:/bin}"
    "LANG=${LANG:-C.UTF-8}"
    "SHINRAI_WS_ROOT=${repo}"
    "SHINRAI_PRODUCT_ENV=${env_file}"
    "SHINRAI_RUNTIME_ROOT=${runtime_root}"
    "SHINRAI_HERMES_VENV=${hermes_venv}"
  )
  if [[ -n "$bind_host" ]]; then
    SHINRAI_RUNTIME_CONTROL_ENV+=("SHINRAI_RUNTIME_BIND_HOST=${bind_host}")
  fi
}

# Build the exact clean environment inherited by a hermes runtime before its
# private home configuration is loaded. Product credentials are intentionally
# absent even if they are exported in the deploy caller's environment.
shinrai_build_runtime_child_env() {
  SHINRAI_RUNTIME_CHILD_ENV=(
    "HOME=${HOME:?HOME required}"
    "PATH=${PATH:-/usr/local/bin:/usr/bin:/bin}"
    "LANG=${LANG:-C.UTF-8}"
    "SHINRAI_HERMES_VENV=${SHINRAI_HERMES_VENV:?SHINRAI_HERMES_VENV required}"
    "HERMES_REDACT_SECRETS=true"
    "SEARXNG_URL=${SEARXNG_URL:?SEARXNG_URL required}"
    "SHINRAI_FASTLANE_URL=${SHINRAI_FASTLANE_URL:?SHINRAI_FASTLANE_URL required}"
    "SHINRAI_GENIUS_MODEL=${SHINRAI_GENIUS_MODEL:?SHINRAI_GENIUS_MODEL required}"
    "SHINRAI_FASTLANE_MODEL=${SHINRAI_FASTLANE_MODEL:?SHINRAI_FASTLANE_MODEL required}"
  )
  if [[ -n "${SHINRAI_BROWSER_RENDER:-}" ]]; then
    SHINRAI_RUNTIME_CHILD_ENV+=("SHINRAI_BROWSER_RENDER=${SHINRAI_BROWSER_RENDER}")
  fi
  if [[ -n "${PLAYWRIGHT_BROWSERS_PATH:-}" ]]; then
    SHINRAI_RUNTIME_CHILD_ENV+=("PLAYWRIGHT_BROWSERS_PATH=${PLAYWRIGHT_BROWSERS_PATH}")
  fi
}
