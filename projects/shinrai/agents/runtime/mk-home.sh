#!/usr/bin/env bash
# mk-home.sh — instantiate a SHINRAI hermes runtime home for ONE (tenant, product).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# One HERMES_HOME per tenant×product (memory/skills/state.db/cron are process-global
# in hermes — sharing a home across products would violate Edu⟂Corp by construction).
#
# Usage:
#   bash mk-home.sh <home-dir> <product> <base-url> <api-port> <model-name> \
#     3<<<"$api_key" 4<<<"$moat_secret" 5<<<"$runtime_service_key"
#
# File descriptors 3, 4, and 5 carry the API key, moat secret, and runtime read
# service key. They are never accepted through argv or inherited environment.
# An empty API-key record mints a new key; empty moat/service records preserve
# fail-closed tool behavior.
#
# Writes: config.yaml (from home-template, endpoint substituted), SOUL.md (the
# bilingual 信頼 identity), .env (API_SERVER_* — loopback bind + required key).
# Prints the API key on stdout (the caller writes it to protected product.env).
set -euo pipefail
umask 077

die() { printf '[mk-home] ERROR: %s\n' "$*" >&2; exit 1; }

[[ "$#" -eq 5 ]] || die "expected 5 nonsecret arguments and secret FDs 3, 4, 5"

HOME_DIR="${1:?home dir}"
PRODUCT="${2:?product (corporate|education)}"
GENIUS_URL="${3:?OpenAI-compatible base url, e.g. http://127.0.0.1:8090/v1}"
API_PORT="${4:?api server port}"
MODEL_NAME="${5:?model name}"
CORE_INTERNAL_URL="${SHINRAI_CORE_INTERNAL_URL:-http://127.0.0.1:3001/internal/read}"

validate_home_path() {
  python3 - "$HOME_DIR" <<'PY'
import os
import stat
import sys

raw = sys.argv[1]
if not os.path.isabs(raw) or "\x00" in raw or os.path.normpath(raw) != raw:
    raise SystemExit("[mk-home] ERROR: home path must be absolute and canonical")

current = os.path.sep
for component in [part for part in raw.split(os.path.sep) if part]:
    current = os.path.join(current, component)
    try:
        info = os.lstat(current)
    except FileNotFoundError:
        os.mkdir(current, 0o700)
        info = os.lstat(current)
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise SystemExit(f"[mk-home] ERROR: home path component must be a real directory: {current}")
    if info.st_uid not in (os.getuid(), 0):
        raise SystemExit(f"[mk-home] ERROR: home path component has an untrusted owner: {current}")
    if stat.S_IMODE(info.st_mode) & 0o022:
        raise SystemExit(f"[mk-home] ERROR: home path component is group/other writable: {current}")
PY
}

atomic_replace_home_file() {
  local source="${1:?source file required}"
  local target_name="${2:?target name required}"
  validate_home_path
  python3 - "$HOME_DIR" "$source" "$target_name" <<'PY'
import os
import stat
import sys

home, source, target = sys.argv[1:]
if os.path.dirname(source) != home or os.path.basename(source) != target + ".tmp":
    raise SystemExit("[mk-home] ERROR: staged file escaped the runtime home")
if os.path.sep in target or target in {"", ".", ".."}:
    raise SystemExit("[mk-home] ERROR: invalid runtime-home target")

flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
directory_fd = os.open(home, flags)
try:
    staged = os.stat(os.path.basename(source), dir_fd=directory_fd, follow_symlinks=False)
    if not stat.S_ISREG(staged.st_mode) or stat.S_IMODE(staged.st_mode) != 0o600:
        raise SystemExit("[mk-home] ERROR: staged runtime-home file is not a 0600 regular file")
    os.replace(
        os.path.basename(source),
        target,
        src_dir_fd=directory_fd,
        dst_dir_fd=directory_fd,
    )
    installed = os.stat(target, dir_fd=directory_fd, follow_symlinks=False)
    if not stat.S_ISREG(installed.st_mode) or stat.S_IMODE(installed.st_mode) != 0o600:
        raise SystemExit("[mk-home] ERROR: installed runtime-home file is not a 0600 regular file")
finally:
    os.close(directory_fd)
PY
}

validate_home_path

for secret_fd in 3 4 5; do
  : <&"$secret_fd" 2>/dev/null || die "secret fd $secret_fd is not open"
done
API_KEY=""
MOAT_SECRET=""
SERVICE_KEY=""
IFS= read -r API_KEY <&3 || true
IFS= read -r MOAT_SECRET <&4 || true
IFS= read -r SERVICE_KEY <&5 || true
if IFS= read -r _extra <&3 || IFS= read -r _extra <&4 || IFS= read -r _extra <&5; then
  die "secret descriptors must contain exactly one record"
fi
exec 3<&- 4<&- 5<&-
for secret_value in "$API_KEY" "$MOAT_SECRET" "$SERVICE_KEY"; do
  [[ "$secret_value" != *$'\r'* ]] || die "secret descriptors must not contain carriage returns"
done
if [[ -z "$API_KEY" ]]; then
  API_KEY="$(openssl rand -hex 32)"
fi

case "$PRODUCT" in corporate|education|factory) ;; *) echo "invalid product: $PRODUCT" >&2; exit 1;; esac

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SHINRAI_DIR="$(dirname "$HERE")/shinrai"

CONFIG_TMP="$HOME_DIR/config.yaml.tmp"
SOUL_TMP="$HOME_DIR/SOUL.md.tmp"
ENV_TMP="$HOME_DIR/.env.tmp"
cleanup() {
  rm -f -- "$CONFIG_TMP" "$SOUL_TMP" "$ENV_TMP"
}
trap cleanup EXIT HUP INT TERM
for staged in "$CONFIG_TMP" "$SOUL_TMP" "$ENV_TMP"; do
  [[ ! -e "$staged" && ! -L "$staged" ]] || die "staged file already exists: $staged"
  (umask 077; : > "$staged")
  chmod 600 "$staged"
done

# Product-gated write toolsets (Edu⟂Corp at the allow-list level — a corporate
# home never lists grading/exams toolsets and vice versa). All mint-only.
if [[ "$PRODUCT" == "corporate" ]]; then
  TOOLSET_LINES=(shinrai_inbox shinrai_inbox_read shinrai_calendar shinrai_calendar_read shinrai_meetings shinrai_files shinrai_brain shinrai_mesh shinrai_web_read)
elif [[ "$PRODUCT" == "factory" ]]; then
  # FACTORY: email intake (drawings/RFQ) + files + brain + web. No calendar/
  # meetings/grading/exams — those are other products' surfaces (separation).
  TOOLSET_LINES=(shinrai_inbox shinrai_inbox_read shinrai_files shinrai_brain shinrai_mesh shinrai_web_read)
else
  TOOLSET_LINES=(shinrai_files shinrai_brain shinrai_grading shinrai_exams shinrai_mesh shinrai_web_read)
fi
while IFS= read -r line; do
  # Tolerate a CRLF-checked-out template (Windows git autocrlf): strip a trailing
  # carriage return so the "__PRODUCT_TOOLSETS__" exact match + YAML output stay
  # valid. Without this the placeholder is left verbatim → invalid config.yaml.
  line="${line%$'\r'}"
  if [[ "$line" == "__PRODUCT_TOOLSETS__" ]]; then
    for ts in "${TOOLSET_LINES[@]}"; do printf '    - %s\n' "$ts" >> "$CONFIG_TMP"; done
  else
    line="${line//__GENIUS_BASE_URL__/${GENIUS_URL}}"
    printf '%s\n' "${line//__MODEL_NAME__/${MODEL_NAME}}" >> "$CONFIG_TMP"
  fi
done < "$HERE/home-template/config.yaml"
cp "$SHINRAI_DIR/soul/SOUL.md" "$SOUL_TMP"
chmod 600 "$SOUL_TMP"
atomic_replace_home_file "$CONFIG_TMP" config.yaml
atomic_replace_home_file "$SOUL_TMP" SOUL.md

# Curated product-agent skills (define-goal, create-plan, …): copied per-home so
# the vendored hermes `skills` toolset (skills_list/skill_view) discovers them.
# Per-home → namespace-isolated by construction (Edu⟂Corp safe). On-prem, license-
# clean, no egress. See shinrai/skills/README.md.
if [[ -d "$SHINRAI_DIR/skills" ]]; then
  [[ ! -L "$HOME_DIR/skills" ]] || die "runtime skills path must not be a symlink"
  if [[ -e "$HOME_DIR/skills" && ! -d "$HOME_DIR/skills" ]]; then
    die "runtime skills path must be a directory"
  fi
  rm -rf -- "$HOME_DIR/skills"
  mkdir -p "$HOME_DIR/skills"
  cp -R "$SHINRAI_DIR/skills/." "$HOME_DIR/skills/"
fi

# .env is loaded into the process env by hermes (override=true). Default bind is
# 0.0.0.0 so containerized core-be (host.docker.internal / bridge gateway) reaches
# the gateway; key-required auth is the access gate. Override with
# SHINRAI_RUNTIME_BIND_HOST=127.0.0.1 for loopback-only dev.
RUNTIME_BIND_HOST="${SHINRAI_RUNTIME_BIND_HOST:-0.0.0.0}"
{
  printf 'API_SERVER_ENABLED=true\n'
  printf 'API_SERVER_HOST=%s\n' "$RUNTIME_BIND_HOST"
  printf 'API_SERVER_PORT=%s\n' "$API_PORT"
  printf 'API_SERVER_KEY=%s\n' "$API_KEY"
  printf 'SHINRAI_PRODUCT=%s\n' "$PRODUCT"
} > "$ENV_TMP"
if [[ -n "${SEARXNG_URL:-}" ]]; then
  # research toolset gate — the hermes web backend lights up only when set
  echo "SEARXNG_URL=${SEARXNG_URL}" >> "$ENV_TMP"
fi
if [[ -n "${SHINRAI_FASTLANE_URL:-}" ]]; then
  # fast-lane synthesis endpoint — persist so RESEARCH mode survives a standalone
  # gateway restart (else web_research silently degrades to SEARCH mode).
  echo "SHINRAI_FASTLANE_URL=${SHINRAI_FASTLANE_URL}" >> "$ENV_TMP"
fi
if [[ -n "$MOAT_SECRET" ]]; then
  echo "MOAT_SECRET=${MOAT_SECRET}" >> "$ENV_TMP"
else
  echo "WARN: no MOAT_SECRET — mint tools will fail closed in this home" >&2
fi
if [[ -n "$SERVICE_KEY" ]]; then
  echo "SHINRAI_RUNTIME_SERVICE_KEY=${SERVICE_KEY}" >> "$ENV_TMP"
  echo "SHINRAI_CORE_INTERNAL_URL=${CORE_INTERNAL_URL}" >> "$ENV_TMP"
else
  echo "WARN: no SHINRAI_RUNTIME_SERVICE_KEY — read tools will fail closed in this home" >&2
fi
chmod 600 "$ENV_TMP"
atomic_replace_home_file "$ENV_TMP" .env

echo "$API_KEY"
