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
  shinrai_validate_private_file "${1:?bootstrap secret path required}" "operator bootstrap secret" 11 256
}

# Re-enter every privileged launcher from an empty environment before its first
# subprocess. Only non-secret paths, topology, and execution controls survive.
# FD 9 is an internal hand-off marker, so an ambient variable cannot bypass the
# scrub. product.env remains the sole credential authority after re-entry.
shinrai_reexec_clean_launcher() {
  local script="${1:?launcher path required}"
  shift
  local marker=""
  local name value
  local -a clean_env

  if { IFS= read -r marker <&9; } 2>/dev/null && [[ "$marker" == "shinrai-clean-launcher-v1" ]]; then
    exec 9<&-
    return 0
  fi

  for name in \
    RUNTIME_PORT_CORPORATE RUNTIME_PORT_EDUCATION \
    RUNTIME_PORT_CORPORATE_FAST RUNTIME_PORT_EDUCATION_FAST
  do
    if [[ -n "${!name+x}" ]]; then
      shinrai_private_file_error \
        "ambient $name is forbidden; configure runtime ports only in SHINRAI_PRODUCT_ENV" || return 1
    fi
  done

  [[ "$script" == /* ]] || script="$PWD/$script"
  clean_env=(
    "HOME=${HOME:-/home/dev}"
    "PATH=${PATH:-/usr/local/bin:/usr/bin:/bin}"
    "LANG=${LANG:-C.UTF-8}"
  )
  for name in \
    LC_ALL LC_CTYPE TZ TMPDIR TERM \
    DOCKER_HOST DOCKER_CONTEXT DOCKER_CONFIG \
    SHINRAI_WS_ROOT SHINRAI_REPO SHINRAI_PRODUCT_ENV SHINRAI_RUNTIME_ROOT \
    SHINRAI_HERMES_SRC SHINRAI_HERMES_VENV \
    SHINRAI_SKIP_GIT_PULL SHINRAI_SKIP_QWOPUS SHINRAI_START_LEGACY_QWOPUS \
    SHINRAI_BROWSER_RENDER PLAYWRIGHT_BROWSERS_PATH \
    HERMES_REDACT_SECRETS SEARXNG_URL \
    SHINRAI_AI_BASE_URL SHINRAI_GENIUS_URL SHINRAI_FASTLANE_URL SHINRAI_SEARXNG_URL \
    SHINRAI_GENIUS_MODEL SHINRAI_FASTLANE_MODEL SHINRAI_RUNTIME_BIND_HOST \
    SHINRAI_CORE_INTERNAL_URL SHINRAI_DOCKER_HOST_GATEWAY SHINRAI_FASTLANE_PORT \
    CLOUDFLARED_CREDENTIALS_FILE \
    USERPROFILE LOCALAPPDATA APPDATA HOMEDRIVE HOMEPATH SYSTEMROOT WINDIR COMPUTERNAME \
    HERMES_HOME PYTHONPATH
  do
    value="${!name-}"
    [[ -n "$value" ]] && clean_env+=("$name=$value")
  done

  # Prefer env/bash on PATH (Git Bash / WSL / Linux); absolute /usr/bin paths break on some hosts.
  local env_bin bash_bin
  env_bin="$(command -v env || true)"
  bash_bin="$(command -v bash || true)"
  [[ -n "$env_bin" && -n "$bash_bin" ]] \
    || { echo "ERROR: env/bash required for clean launcher reexec" >&2; return 1; }
  exec -c "$env_bin" "${clean_env[@]}" "$bash_bin" "$script" "$@" 9<<<"shinrai-clean-launcher-v1"
}

# Parse the trusted dotenv as data, never shell code. Values are assigned
# literally and have their export bit cleared, including values that arrived in
# the clean launcher's non-secret topology allowlist.
shinrai_load_dotenv_literal() {
  local env_file="${1:?product env path required}"
  local line trimmed name value first last

  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%$'\r'}"
    trimmed="${line#"${line%%[![:space:]]*}"}"
    [[ -z "$trimmed" || "$trimmed" == \#* ]] && continue
    [[ "$trimmed" != export[[:space:]]* ]] \
      || shinrai_private_file_error "product env must not contain export statements" || return 1
    if [[ "$line" =~ ^([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]]; then
      name="${BASH_REMATCH[1]}"
      value="${BASH_REMATCH[2]}"
    else
      shinrai_private_file_error "product env contains an invalid assignment" || return 1
    fi
    case "$name" in
      HOME|PATH|IFS|BASH*|SHELLOPTS|ENV|CDPATH)
        shinrai_private_file_error "product env contains a reserved shell variable: $name" || return 1
        ;;
    esac
    if (( ${#value} >= 2 )); then
      first="${value:0:1}"
      last="${value: -1}"
      if [[ "$first" == '"' || "$first" == "'" ]]; then
        [[ "$last" == "$first" ]] \
          || shinrai_private_file_error "product env has an unterminated quoted value for $name" || return 1
        value="${value:1:${#value}-2}"
      fi
    fi
    printf -v "$name" '%s' "$value"
    export -n "${name?}" 2>/dev/null || true
  done < "$env_file"
}

shinrai_resolve_runtime_ports() {
  local index name value port_number
  local seen=" "
  local -a names=(
    RUNTIME_PORT_CORPORATE
    RUNTIME_PORT_EDUCATION
    RUNTIME_PORT_CORPORATE_FAST
    RUNTIME_PORT_EDUCATION_FAST
  )

  for index in "${!names[@]}"; do
    name="${names[$index]}"
    value="${!name-}"
    [[ -n "$value" ]] \
      || shinrai_private_file_error "$name is required in SHINRAI_PRODUCT_ENV" || return 1
    [[ "$value" =~ ^[0-9]+$ ]] \
      || shinrai_private_file_error "$name must be a decimal TCP port" || return 1
    (( ${#value} <= 5 )) \
      || shinrai_private_file_error "$name must be between 1024 and 65535" || return 1
    port_number=$((10#$value))
    if (( port_number < 1024 || port_number > 65535 )); then
      shinrai_private_file_error "$name must be between 1024 and 65535" || return 1
    fi
    if [[ "$seen" == *" $port_number "* ]]; then
      shinrai_private_file_error "runtime ports must be unique; $name duplicates $port_number" || return 1
    fi
    seen+="$port_number "
    printf -v "$name" '%d' "$port_number"
    export -n "${name?}" 2>/dev/null || true
  done
}

# Validate and load the one operator-owned Core contract. Callers may use the
# loaded shell variables, but none of the file values are exported.
shinrai_load_core_compose_contract() {
  local env_file="${1:?product env path required}"

  shinrai_validate_product_env "$env_file" || return 1
  unset RUNTIME_PORT_CORPORATE RUNTIME_PORT_EDUCATION \
    RUNTIME_PORT_CORPORATE_FAST RUNTIME_PORT_EDUCATION_FAST
  shinrai_load_dotenv_literal "$env_file" || return 1
  [[ -n "${SHINRAI_OPERATOR_BOOTSTRAP_EMAIL:-}" ]] \
    || shinrai_private_file_error "SHINRAI_OPERATOR_BOOTSTRAP_EMAIL is required" || return 1
  [[ -n "${SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE:-}" ]] \
    || shinrai_private_file_error "SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE is required" || return 1
  shinrai_validate_bootstrap_secret "$SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE" || return 1
  shinrai_resolve_runtime_ports
}

# Stop every old Hermes gateway. sudo is best-effort, but the unprivileged
# fallback is always attempted and final process absence is mandatory.
shinrai_stop_runtime_gateways() {
  local pattern="hermes_cli.main gateway"
  local status

  command -v pkill >/dev/null 2>&1 \
    || shinrai_private_file_error "pkill is required to stop stale runtimes" || return 1
  command -v pgrep >/dev/null 2>&1 \
    || shinrai_private_file_error "pgrep is required to verify stale runtimes stopped" || return 1
  if command -v sudo >/dev/null 2>&1; then
    sudo pkill -f "$pattern" 2>/dev/null || true
  fi
  pkill -f "$pattern" 2>/dev/null || true
  for _ in 1 2 3 4 5; do
    if pgrep -f "$pattern" >/dev/null 2>&1; then
      status=0
    else
      status=$?
    fi
    case "$status" in
      0) sleep 1 ;;
      1) return 0 ;;
      *)
        shinrai_private_file_error "pgrep failed while verifying runtime shutdown (status $status)"
        return 1
        ;;
    esac
  done
  shinrai_private_file_error "stale Hermes gateways remain after privileged and unprivileged stop attempts"
}

# Probe an authenticated, side-effect-free Hermes endpoint. The key travels on
# stdin as a curl header file, never in argv or inherited environment.
shinrai_runtime_auth_probe() {
  local port="${1:?runtime port required}"
  local key="${2:?runtime key required}"
  local code

  code="$(printf 'Authorization: Bearer %s\n' "$key" | \
    curl -sS -m 8 -o /dev/null -w '%{http_code}' --header @- \
      "http://127.0.0.1:${port}/v1/models" 2>/dev/null)" || return 1
  [[ "$code" == "200" ]]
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
    "RUNTIME_PORT_CORPORATE=${RUNTIME_PORT_CORPORATE:?runtime ports not resolved}"
    "RUNTIME_PORT_EDUCATION=${RUNTIME_PORT_EDUCATION:?runtime ports not resolved}"
    "RUNTIME_PORT_CORPORATE_FAST=${RUNTIME_PORT_CORPORATE_FAST:?runtime ports not resolved}"
    "RUNTIME_PORT_EDUCATION_FAST=${RUNTIME_PORT_EDUCATION_FAST:?runtime ports not resolved}"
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
