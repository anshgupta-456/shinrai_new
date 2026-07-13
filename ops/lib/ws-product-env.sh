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
