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
GENIUS_URL="${3:?OpenAI-compatible base url, e.g. http://127.0.0.1:8003/v1}"
API_PORT="${4:?api server port}"
MODEL_NAME="${5:?model name}"
CORE_INTERNAL_URL="${SHINRAI_CORE_INTERNAL_URL:-http://127.0.0.1:3001/internal/read}"

# W0.2 sampling policy for the AGENTIC turn (the primary generation path).
# Deterministic by default: this lane answers grounded questions and drafts
# grading, where a resampled digit is a wrong answer. Fail CLOSED on a malformed
# value — silently falling back to a different sampling regime than the operator
# asked for is exactly the class of bug this wave exists to remove.
GENIUS_TEMPERATURE="${SHINRAI_GENIUS_TEMPERATURE:-0}"
GENIUS_SEED="${SHINRAI_GENIUS_SEED:-${SHINRAI_EVAL_SEED:-}}"
# Per-turn reasoning + output budget. Defaults target a GPU genius: CoT ON, and a
# budget large enough that reasoning tokens do not crowd out the answer. On a CPU
# lane set SHINRAI_GENIUS_THINKING=false (unbounded thinking never returns there).
GENIUS_THINKING="${SHINRAI_GENIUS_THINKING:-true}"
GENIUS_MAX_TOKENS="${SHINRAI_GENIUS_MAX_TOKENS:-8192}"
[[ "$GENIUS_THINKING" == "true" || "$GENIUS_THINKING" == "false" ]] \
  || die "SHINRAI_GENIUS_THINKING must be true or false (got '$GENIUS_THINKING')"
[[ "$GENIUS_MAX_TOKENS" =~ ^[0-9]+$ ]] && [[ "$GENIUS_MAX_TOKENS" -gt 0 ]] \
  || die "SHINRAI_GENIUS_MAX_TOKENS must be a positive integer (got '$GENIUS_MAX_TOKENS')"
[[ "$GENIUS_TEMPERATURE" =~ ^[0-9]+(\.[0-9]+)?$ ]] \
  || die "SHINRAI_GENIUS_TEMPERATURE must be a non-negative number (got '$GENIUS_TEMPERATURE')"
if [[ -n "$GENIUS_SEED" ]]; then
  [[ "$GENIUS_SEED" =~ ^[0-9]+$ ]] \
    || die "SHINRAI_GENIUS_SEED must be a non-negative integer (got '$GENIUS_SEED')"
fi

validate_home_path() {
  python3 - "$HOME_DIR" <<'PY'
import os
import stat
import sys

raw = sys.argv[1]
# Git Bash / MSYS passes /c/Users/... — Windows CPython rejects that as non-absolute.
if os.name == "nt" and len(raw) >= 3 and raw[0] == "/" and raw[2] == "/" and raw[1].isalpha():
    raw = f"{raw[1].upper()}:{raw[2:].replace('/', os.sep)}"
raw = os.path.abspath(os.path.expanduser(raw))
if "\x00" in raw:
    raise SystemExit("[mk-home] ERROR: home path must not contain NUL")
# Re-canonicalize after MSYS→Windows rewrite
raw = os.path.normpath(raw)
if not os.path.isabs(raw):
    raise SystemExit("[mk-home] ERROR: home path must be absolute and canonical")
# Do NOT print(raw) here — stdout is reserved for the API key only.
# Windows callers normalize via the separate MSYS block below.

current = os.path.splitdrive(raw)[0] + os.sep if os.name == "nt" else os.path.sep
parts = []
drive, tail = os.path.splitdrive(raw)
if drive:
    current = drive + os.sep
    rest = tail.lstrip("\\/")
else:
    current = os.sep
    rest = raw.lstrip("/")
for component in [p for p in rest.replace("\\", "/").split("/") if p]:
    current = os.path.join(current, component)
    try:
        info = os.lstat(current)
    except FileNotFoundError:
        os.mkdir(current, 0o700)
        info = os.lstat(current)
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise SystemExit(f"[mk-home] ERROR: home path component must be a real directory: {current}")
    # Windows ACLs ≠ Unix uid/mode — skip uid/writable checks on nt.
    if os.name != "nt":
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
# Normalize for Windows path comparisons (forward vs backslash).
home = os.path.normpath(home)
source = os.path.normpath(source)
if os.path.dirname(source) != home or os.path.basename(source) != target + ".tmp":
    raise SystemExit("[mk-home] ERROR: staged file escaped the runtime home")
if os.path.sep in target or "/" in target or target in {"", ".", ".."}:
    raise SystemExit("[mk-home] ERROR: invalid runtime-home target")

if os.name == "nt":
    # Windows: no reliable dir_fd + O_NOFOLLOW semantics; still refuse escapes above.
    staged = os.stat(source, follow_symlinks=False)
    if not stat.S_ISREG(staged.st_mode):
        raise SystemExit("[mk-home] ERROR: staged runtime-home file is not a regular file")
    # NTFS permission bits are not POSIX 0600 — skip mode equality.
    dest = os.path.join(home, target)
    os.replace(source, dest)
    installed = os.stat(dest, follow_symlinks=False)
    if not stat.S_ISREG(installed.st_mode):
        raise SystemExit("[mk-home] ERROR: installed runtime-home file is not a regular file")
else:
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

# On Windows, validate_home_path prints the MSYS→drive normalized absolute path.
if [[ "$(uname -s 2>/dev/null || true)" == MINGW* ]] || [[ "$(uname -s 2>/dev/null || true)" == MSYS* ]]; then
  _norm="$(python3 - "$HOME_DIR" <<'PY'
import os, sys
raw = sys.argv[1]
if os.name == "nt" and len(raw) >= 3 and raw[0] == "/" and raw[2] == "/" and raw[1].isalpha():
    raw = f"{raw[1].upper()}:{raw[2:].replace('/', os.sep)}"
print(os.path.normpath(os.path.abspath(os.path.expanduser(raw))))
PY
)"
  [[ -n "$_norm" ]] && HOME_DIR="$_norm"
fi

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

# Delegation cap = Core's batch width, from the SAME env var Core reads
# (SHINRAI_AGENT_PARALLEL, default 8, clamp [1,32] — mirrors agentParallelism.ts
# exactly). hermes hard-refuses a tasks[] longer than this cap (no overflow
# queue), so if the two constants drift a full batch 400s before any child
# runs; they drifted once already (4 → 8 by hand). SHINRAI_DELEGATION_MAX_CHILDREN
# is the explicit override when the home cap must intentionally differ.
DELEGATION_MAX_CHILDREN="${SHINRAI_DELEGATION_MAX_CHILDREN:-${SHINRAI_AGENT_PARALLEL:-8}}"
if ! [[ "$DELEGATION_MAX_CHILDREN" =~ ^[0-9]+$ ]] || (( DELEGATION_MAX_CHILDREN < 1 )); then
  DELEGATION_MAX_CHILDREN=8
elif (( DELEGATION_MAX_CHILDREN > 32 )); then
  DELEGATION_MAX_CHILDREN=32
fi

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
  TOOLSET_LINES=(shinrai_inbox shinrai_inbox_read shinrai_calendar shinrai_calendar_read shinrai_meetings shinrai_files shinrai_files_read shinrai_brain shinrai_mesh shinrai_web_read)
elif [[ "$PRODUCT" == "factory" ]]; then
  # FACTORY: email intake (drawings/RFQ) + files + brain + web. No calendar/
  # meetings/grading/exams — those are other products' surfaces (separation).
  # shinrai_files_read (files_list / file_read) since 2026-11-27: without it the Factory
  # assistant could not open a Factory file it was asked about (the harness gateway has them).
  TOOLSET_LINES=(shinrai_inbox shinrai_inbox_read shinrai_files shinrai_files_read shinrai_brain shinrai_mesh shinrai_web_read)
else
  TOOLSET_LINES=(shinrai_files shinrai_files_read shinrai_brain shinrai_grading shinrai_exams shinrai_mesh shinrai_web_read)
fi
while IFS= read -r line; do
  # Tolerate a CRLF-checked-out template (Windows git autocrlf): strip a trailing
  # carriage return so the "__PRODUCT_TOOLSETS__" exact match + YAML output stay
  # valid. Without this the placeholder is left verbatim → invalid config.yaml.
  line="${line%$'\r'}"
  if [[ "$line" == "__PRODUCT_TOOLSETS__" ]]; then
    for ts in "${TOOLSET_LINES[@]}"; do printf '    - %s\n' "$ts" >> "$CONFIG_TMP"; done
  elif [[ "$line" == "__GENIUS_SAMPLING__" ]]; then
    # Expanded as whole LINES (not an inline substitution) so an unset seed emits
    # no key at all — `seed:` with an empty value is not valid config.
    printf '    temperature: %s\n' "$GENIUS_TEMPERATURE" >> "$CONFIG_TMP"
    if [[ -n "$GENIUS_SEED" ]]; then
      printf '    seed: %s\n' "$GENIUS_SEED" >> "$CONFIG_TMP"
    fi
  else
    line="${line//__GENIUS_BASE_URL__/${GENIUS_URL}}"
    line="${line//__MODEL_NAME__/${MODEL_NAME}}"
    line="${line//__GENIUS_THINKING__/${GENIUS_THINKING}}"
    line="${line//__GENIUS_MAX_TOKENS__/${GENIUS_MAX_TOKENS}}"
    line="${line//__DELEGATION_MAX_CHILDREN__/${DELEGATION_MAX_CHILDREN}}"
    # Genius proxy Bearer (Spark token). Empty → hermes may use no-key-required
    # for unauthenticated local llama-server; Spark cutover MUST supply a key.
    _GKEY="${SHINRAI_GENIUS_API_KEY:-${OPENAI_API_KEY:-${SHINRAI_SPARK_TOKEN:-}}}"
    line="${line//__GENIUS_API_KEY__/${_GKEY}}"
    printf '%s\n' "$line" >> "$CONFIG_TMP"
  fi
done < "$HERE/home-template/config.yaml"
cp "$SHINRAI_DIR/soul/SOUL.md" "$SOUL_TMP"
chmod 600 "$SOUL_TMP"
atomic_replace_home_file "$CONFIG_TMP" config.yaml
atomic_replace_home_file "$SOUL_TMP" SOUL.md

# Curated product-agent skills (define-goal, create-plan, …): copied per-home.
# Per-home → namespace-isolated by construction (Edu⟂Corp safe). On-prem, license-
# clean, no egress. Inert today: the home offers no `skills` toolset (it bundles
# skill_manage, which writes what every later session obeys — see the template's
# platform_toolsets), so hermes neither lists nor loads them; they wait for a
# read-only skills path. See shinrai/skills/README.md.
if [[ -d "$SHINRAI_DIR/skills" ]]; then
  [[ ! -L "$HOME_DIR/skills" ]] || die "runtime skills path must not be a symlink"
  if [[ -e "$HOME_DIR/skills" && ! -d "$HOME_DIR/skills" ]]; then
    die "runtime skills path must be a directory"
  fi
  rm -rf -- "$HOME_DIR/skills"
  mkdir -p "$HOME_DIR/skills"
  cp -R "$SHINRAI_DIR/skills/." "$HOME_DIR/skills/"
fi

# Built-in memory is off (the template pins memory_enabled / user_profile_enabled
# false), but a home provisioned before that still holds what the memory tool
# wrote there, which any turn that had read an outsider's mail could have filled.
# hermes would read MEMORY.md / USER.md back into every session's system prompt
# the day memory is switched on again, so they go — with the skills/ guards:
# never through a symlink, and only regular files inside the home.
MEMORIES_DIR="$HOME_DIR/memories"
if [[ -e "$MEMORIES_DIR" || -L "$MEMORIES_DIR" ]]; then
  [[ ! -L "$MEMORIES_DIR" ]] || die "runtime memories path must not be a symlink"
  [[ -d "$MEMORIES_DIR" ]] || die "runtime memories path must be a directory"
  for memory_file in "$MEMORIES_DIR/MEMORY.md" "$MEMORIES_DIR/USER.md"; do
    [[ ! -L "$memory_file" ]] || die "runtime memory file must not be a symlink: $memory_file"
    if [[ -e "$memory_file" && ! -f "$memory_file" ]]; then
      die "runtime memory file must be a regular file: $memory_file"
    fi
    rm -f -- "$memory_file"
  done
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
# Spark/H200 genius OpenAI proxy requires Bearer = SPARK token (Hermes custom provider).
_GENIUS_KEY="${SHINRAI_GENIUS_API_KEY:-${OPENAI_API_KEY:-${SHINRAI_SPARK_TOKEN:-}}}"
if [[ -n "$_GENIUS_KEY" ]]; then
  echo "OPENAI_API_KEY=${_GENIUS_KEY}" >> "$ENV_TMP"
  echo "SHINRAI_GENIUS_API_KEY=${_GENIUS_KEY}" >> "$ENV_TMP"
fi
if [[ -n "${SHINRAI_MOAT_UNSIGNED_INTENT:-}" ]] || [[ "${SHINRAI_LOCAL_FIRST:-}" == "1" ]] || [[ "${SHINRAI_LOCAL_FIRST:-}" == "true" ]]; then
  # B6 local-first: Hermes emits unsigned ActionIntent; Core holds SHINRAI_MOAT_SECRET.
  # Do NOT write MOAT_SECRET into the runtime home even if fd 4 provided it.
  echo "SHINRAI_MOAT_UNSIGNED_INTENT=1" >> "$ENV_TMP"
  # Also asked for directly (2026-11-08): a runtime on a shared server keeps nothing between runs; Core sends the history.
  if [[ "${SHINRAI_LOCAL_FIRST:-}" == "1" ]] || [[ "${SHINRAI_LOCAL_FIRST:-}" == "true" ]] || [[ "${SHINRAI_SESSIONDB_EPHEMERAL:-}" == "1" ]]; then
    # B4/P3: after history-supplied turns, unlink state.db so multi-turn recall
    # cannot depend on Hermes SessionDB (Core catalog is SoR).
    echo "SHINRAI_SESSIONDB_EPHEMERAL=1" >> "$ENV_TMP"
  fi
  if [[ -n "$MOAT_SECRET" ]]; then
    echo "INFO: SHINRAI_LOCAL_FIRST/UNSIGNED — omitting MOAT_SECRET from Hermes home (Core signs)" >&2
  fi
elif [[ -n "$MOAT_SECRET" ]]; then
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
