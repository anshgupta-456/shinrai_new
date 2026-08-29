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
    CLOUDFLARED_CREDENTIALS_FILE CLOUDFLARED_CONFIG_FILE \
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
    # Factory returned as a Core SKU AFTER the four ports above were made
    # mandatory, so it is not in shinrai_resolve_runtime_ports' required set.
    # Its default therefore lives HERE, inside the validated launcher — never in
    # compose, where an unsanctioned `docker compose` could silently pick it up.
    "RUNTIME_PORT_FACTORY=${RUNTIME_PORT_FACTORY:-8805}"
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
    "CLOUDFLARED_CONFIG_FILE=${CLOUDFLARED_CONFIG_FILE:-}" \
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

# Licensed SKU lists for deploy vs resync.
# Unset SHINRAI_PRODUCTS and SHINRAI_ALLOWED_PRODUCTS = workstation default.
# Unknown tokens fail closed. factory is a known SKU: Core deploy skips it;
# ws-runtime-resync.sh includes it.
shinrai_trim_ws() {
  local s="$1"
  s="${s#"${s%%[![:space:]]*}"}"
  s="${s%"${s##*[![:space:]]}"}"
  printf '%s' "$s"
}

shinrai_sku_list_raw() {
  local trimmed
  trimmed="$(shinrai_trim_ws "${SHINRAI_PRODUCTS-}")"
  if [[ -n "$trimmed" ]]; then
    printf '%s' "$trimmed"
    return 0
  fi
  trimmed="$(shinrai_trim_ws "${SHINRAI_ALLOWED_PRODUCTS-}")"
  printf '%s' "$trimmed"
}

# Sets SHINRAI_SKU_SEEN to a space-padded token list (corporate|education|factory).
shinrai_parse_sku_seen() {
  local raw="$1" token
  SHINRAI_SKU_SEEN=" "
  raw="${raw//,/ }"
  for token in $raw; do
    case "$token" in
      corporate|education|factory)
        if [[ "$SHINRAI_SKU_SEEN" != *" $token "* ]]; then
          SHINRAI_SKU_SEEN+="$token "
        fi
        ;;
      *)
        shinrai_private_file_error \
          "SHINRAI_PRODUCTS/SHINRAI_ALLOWED_PRODUCTS is misconfigured: unknown SKU ${token}"
        return 1
        ;;
    esac
  done
}

shinrai_hermes_deploy_products() {
  local raw
  SHINRAI_HERMES_PRODUCTS=()
  raw="$(shinrai_sku_list_raw)"
  if [[ -z "$raw" ]]; then
    SHINRAI_HERMES_PRODUCTS=(corporate education)
    return 0
  fi
  shinrai_parse_sku_seen "$raw" || return 1
  [[ "$SHINRAI_SKU_SEEN" == *" corporate "* ]] && SHINRAI_HERMES_PRODUCTS+=(corporate)
  [[ "$SHINRAI_SKU_SEEN" == *" education "* ]] && SHINRAI_HERMES_PRODUCTS+=(education)
  return 0
}

shinrai_runtime_resync_products() {
  local raw
  SHINRAI_RUNTIME_PRODUCTS=()
  raw="$(shinrai_sku_list_raw)"
  if [[ -z "$raw" ]]; then
    SHINRAI_RUNTIME_PRODUCTS=(corporate education factory)
    return 0
  fi
  shinrai_parse_sku_seen "$raw" || return 1
  [[ "$SHINRAI_SKU_SEEN" == *" corporate "* ]] && SHINRAI_RUNTIME_PRODUCTS+=(corporate)
  [[ "$SHINRAI_SKU_SEEN" == *" education "* ]] && SHINRAI_RUNTIME_PRODUCTS+=(education)
  [[ "$SHINRAI_SKU_SEEN" == *" factory "* ]] && SHINRAI_RUNTIME_PRODUCTS+=(factory)
  return 0
}

# ── Per-tenant hermes homes (education-improvement-plan §5.1 / P9·6.4) ────────
# Hermes memory, skills, and SessionDB are process-global per HERMES_HOME, so a
# multi-tenant deployment isolates tenants by binding ONE home per tenant×product.
# Core's resolver (BE/src/lib/agentRuntime.ts runtimeFor) reads the pair
#   SHINRAI_AGENT_RUNTIME_URL_<PRODUCT>__T_<SLUG>
#   SHINRAI_AGENT_RUNTIME_KEY_<PRODUCT>__T_<SLUG>
# and this is the write side. Unset SHINRAI_RUNTIME_TENANTS => nothing is minted
# and every turn keeps using the per-product home, byte-identical to today.

# MUST mirror agentRuntime.ts `tenantEnvSlug` EXACTLY. The slug IS the contract
# between minting here and resolving there; ops/tests pins it against the real
# TypeScript function so the two cannot drift.
shinrai_tenant_env_slug() {
  local s
  s="$(printf '%s' "${1-}" | tr '[:lower:]' '[:upper:]' | sed 's/[^A-Z0-9]/_/g')"
  printf '%s' "${s:0:64}"
}

# Sets SHINRAI_RUNTIME_TENANT_LIST from SHINRAI_RUNTIME_TENANTS (comma/space).
# Fails closed on a malformed id and — the property that matters — on two ids
# that collapse to the SAME env slug. "school.a" and "school-a" both slug to
# SCHOOL_A; minting both would silently put two tenants on ONE hermes home and
# share their memory, which is the exact leak this feature exists to close.
shinrai_runtime_tenants() {
  local raw token slug seen=" "
  SHINRAI_RUNTIME_TENANT_LIST=()
  raw="$(shinrai_trim_ws "${SHINRAI_RUNTIME_TENANTS-}")"
  [[ -z "$raw" ]] && return 0
  raw="${raw//,/ }"
  for token in $raw; do
    if [[ ! "$token" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ ]]; then
      shinrai_private_file_error "SHINRAI_RUNTIME_TENANTS has an invalid tenant id: ${token}"
      return 1
    fi
    slug="$(shinrai_tenant_env_slug "$token")"
    if [[ "$seen" == *" $slug "* ]]; then
      shinrai_private_file_error \
        "SHINRAI_RUNTIME_TENANTS: '${token}' collides with an earlier tenant on env slug ${slug} — two tenants would share one hermes home"
      return 1
    fi
    seen+="$slug "
    SHINRAI_RUNTIME_TENANT_LIST+=("$token")
  done
  return 0
}

# Deterministic port for the Nth tenant×product home, so re-running resync
# reuses the same home and the same port instead of renumbering everything.
# Refuses to overlap the fixed product ports — a tenant home stealing :8802
# would take the shared Education runtime down.
#
# CAVEAT, by design and worth knowing before you edit the list: the index is a
# position in SHINRAI_RUNTIME_TENANTS, so REMOVING a tenant from the middle
# shifts every tenant after it onto new ports and new home directories (their
# memory stays behind in the old directory). APPEND new tenants; to retire one,
# leave its slot or accept a full re-mint. Position-independent hashing was
# rejected: it trades this visible, one-time cost for silent collisions.
shinrai_tenant_runtime_port() {
  local index="${1:?tenant home index required}"
  local base="${SHINRAI_RUNTIME_TENANT_PORT_BASE:-8810}"
  local port fixed
  [[ "$base" =~ ^[0-9]+$ ]] \
    || { shinrai_private_file_error "SHINRAI_RUNTIME_TENANT_PORT_BASE must be a decimal port"; return 1; }
  port=$(( base + index ))
  if (( port < 1024 || port > 65535 )); then
    shinrai_private_file_error "tenant runtime port ${port} is out of range"
    return 1
  fi
  for fixed in \
    "${RUNTIME_PORT_CORPORATE:-8801}" "${RUNTIME_PORT_EDUCATION:-8802}" \
    "${RUNTIME_PORT_CORPORATE_FAST:-8803}" "${RUNTIME_PORT_EDUCATION_FAST:-8804}" \
    "${RUNTIME_PORT_FACTORY:-8805}"
  do
    if (( port == fixed )); then
      shinrai_private_file_error \
        "tenant runtime port ${port} collides with a shared product runtime port — raise SHINRAI_RUNTIME_TENANT_PORT_BASE"
      return 1
    fi
  done
  printf '%d' "$port"
}

# Home label (also the runtime directory name) for one tenant×product.
shinrai_tenant_runtime_label() {
  local product="${1:?product required}"
  local tenant="${2:?tenant required}"
  local slug
  slug="$(shinrai_tenant_env_slug "$tenant" | tr '[:upper:]' '[:lower:]' | tr '_' '-')"
  printf '%s-t-%s' "$product" "$slug"
}

# Compose can only pass an ENUMERATED environment to core-be (the auth-boundary
# allowlist doctrine — widening it to env_file would hand the container every
# secret in product.env). Per-tenant pairs are dynamic, so they arrive as a
# generated, reviewable override naming each variable explicitly.
# Writes nothing and returns 1 when there are no tenant homes, so the caller can
# skip the override file entirely rather than mount an empty one.
shinrai_render_tenant_runtime_compose() {
  local out="${1:?override path required}"
  local -n _pairs="${2:?pairs array name required}"
  local entry name value
  (( ${#_pairs[@]} > 0 )) || return 1
  umask 077
  {
    printf '# generated by shinrai_render_tenant_runtime_compose — do not edit by hand\n'
    printf '# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社\n'
    printf '# Per-tenant hermes homes (education-improvement-plan §5.1 / P9·6.4).\n'
    printf '# Regenerated by ops/ws-runtime-resync.sh; every variable is named\n'
    printf '# explicitly so core-be keeps its enumerated-environment boundary.\n'
    printf 'services:\n'
    printf '  core-be:\n'
    printf '    environment:\n'
    for entry in "${_pairs[@]}"; do
      name="${entry%%=*}"
      value="${entry#*=}"
      printf '      %s: %s\n' "$name" "$value"
    done
  } > "$out"
  chmod 600 "$out"
}

shinrai_runtime_port_for() {
  case "$1" in
    corporate) printf '%s' "${RUNTIME_PORT_CORPORATE:-8801}" ;;
    education) printf '%s' "${RUNTIME_PORT_EDUCATION:-8802}" ;;
    factory) printf '%s' "${RUNTIME_PORT_FACTORY:-8805}" ;;
    corporate-fast) printf '%s' "${RUNTIME_PORT_CORPORATE_FAST:-8803}" ;;
    education-fast) printf '%s' "${RUNTIME_PORT_EDUCATION_FAST:-8804}" ;;
    *) return 1 ;;
  esac
}

# Client-site systemd instances (shinrai-hermes@<sku>). Same licensed list as resync.
shinrai_client_runtime_units() {
  local product
  SHINRAI_CLIENT_RUNTIME_UNITS=()
  shinrai_runtime_resync_products || return 1
  for product in "${SHINRAI_RUNTIME_PRODUCTS[@]}"; do
    SHINRAI_CLIENT_RUNTIME_UNITS+=("shinrai-hermes@${product}")
  done
}

shinrai_cloudflared_public_host() {
  local host
  host="$(shinrai_trim_ws "${SHINRAI_PUBLIC_HOST:-}")"
  printf '%s' "${host:-shinrai.shristyverse.com}"
}

shinrai_cloudflared_api_host() {
  local host
  host="$(shinrai_trim_ws "${SHINRAI_API_PUBLIC_HOST:-}")"
  printf '%s' "${host:-shinrai-api.shristyverse.com}"
}

shinrai_cloudflared_tunnel_id() {
  local id
  id="$(shinrai_trim_ws "${CLOUDFLARED_TUNNEL_ID:-}")"
  printf '%s' "${id:-63218949-4717-4551-a825-4b1932bca56a}"
}

shinrai_cloudflared_token_ok() {
  [[ "$1" =~ ^[A-Za-z0-9._-]+$ ]]
}

# Writes a locally-managed cloudflared ingress file. In-container credentials
# path stays /etc/cloudflared/credentials.json (compose bind-mount).
shinrai_render_cloudflared_config() {
  local out="${1:?cloudflared config path required}"
  local fe api tunnel
  fe="$(shinrai_cloudflared_public_host)"
  api="$(shinrai_cloudflared_api_host)"
  tunnel="$(shinrai_cloudflared_tunnel_id)"
  shinrai_cloudflared_token_ok "$fe" \
    || { shinrai_private_file_error "SHINRAI_PUBLIC_HOST is not a hostname: ${fe}"; return 1; }
  shinrai_cloudflared_token_ok "$api" \
    || { shinrai_private_file_error "SHINRAI_API_PUBLIC_HOST is not a hostname: ${api}"; return 1; }
  shinrai_cloudflared_token_ok "$tunnel" \
    || { shinrai_private_file_error "CLOUDFLARED_TUNNEL_ID is not a tunnel id: ${tunnel}"; return 1; }
  umask 077
  cat > "$out" <<EOF
# generated by shinrai_render_cloudflared_config — do not edit by hand
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
tunnel: ${tunnel}
credentials-file: /etc/cloudflared/credentials.json
ingress:
  - hostname: ${fe}
    service: http://core-fe:3137
  - hostname: ${api}
    service: http://core-be:3001
  - service: http_status:404
EOF
}
