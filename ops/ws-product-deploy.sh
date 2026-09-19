#!/usr/bin/env bash
# ws-product-deploy.sh — pull latest SHINRAI-WS, boot hermes runtimes, deploy product stack.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Run ON the WS (WSL user dev):
#   bash /mnt/d/projects/shinrai-ws/ops/ws-product-deploy.sh
#
# Idempotent: safe to re-run after code updates.
set -euo pipefail

# ── AUTH BOUNDARY: scrub ambient secrets BEFORE the first subprocess ─────────
# Added by b6db35cd "fix(auth): close second review boundaries" (2026-07-14) and
# mechanically LOST from all seven launchers by 25779662 "Restore missing files
# from feat/preset-ui-port" (2026-07-22) — the same restore K-029 records as
# having dropped the /factory rewrite. core-auth-boundary has been correctly RED
# ever since. Restored 2026-08-29 verbatim from 25779662^; do not inline-edit.
SCRIPT_DIR="${BASH_SOURCE[0]%/*}"
[[ "$SCRIPT_DIR" != "${BASH_SOURCE[0]}" ]] || SCRIPT_DIR=.
# shellcheck source=ops/lib/ws-product-env.sh
source "$SCRIPT_DIR/lib/ws-product-env.sh"
shinrai_reexec_clean_launcher "${BASH_SOURCE[0]}" "$@"
SCRIPT_DIR="$(cd -P -- "$SCRIPT_DIR" && pwd -P)"

# CANONICAL checkout = /home/dev/projects/shinrai-ws (ext4). The old /mnt/d
# default silently deployed a STALE checkout on 2026-06-12 (old images, old
# runtime homes, runtimes without the clarify endpoint) — never default there.
REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
# ssh → wsl.exe often leaves HOME as a mangled Windows path; never trust it for secrets.
if [[ -z "${SHINRAI_PRODUCT_ENV:-}" && ( -z "${HOME:-}" || "${HOME}" != /* ) ]]; then
  SHINRAI_PRODUCT_ENV=/home/dev/.shinrai/product.env
fi
ENV_FILE="${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}"
RUNTIME_ROOT="${SHINRAI_RUNTIME_ROOT:-${SHINRAI_PRODUCT_ENV:-}}"
if [[ -n "$RUNTIME_ROOT" ]]; then
  RUNTIME_ROOT="${RUNTIME_ROOT%/*}"
fi
RUNTIME_ROOT="${RUNTIME_ROOT:-$HOME/.shinrai/runtime}"
if [[ "${RUNTIME_ROOT}" != /* ]]; then
  RUNTIME_ROOT=/home/dev/.shinrai/runtime
fi
# Direct llama-server endpoints (the on-prem inference servers). SHINRAI's
# agentic runtime needs working OpenAI tool_calls; the sarkaar :8090 gateway
# hangs on tool-call requests (verified 2026-07-01), so the runtime + BE reach
# the llama-servers directly. Set SHINRAI_AI_BASE_URL to route through a
# gateway instead (e.g. http://127.0.0.1:8090/v1) once it passes tools reliably.
AI_GATEWAY_URL="${SHINRAI_AI_BASE_URL:-}"
GENIUS_URL="${SHINRAI_GENIUS_URL:-${AI_GATEWAY_URL:-http://127.0.0.1:8003/v1}}"
GENIUS_MODEL="${SHINRAI_GENIUS_MODEL:-shinrai-genius}"
FASTLANE_MODEL="${SHINRAI_FASTLANE_MODEL:-shinrai-fast}"
LOG_DIR="$RUNTIME_ROOT/logs"

log() { printf '[ws-product-deploy] %s\n' "$*"; }
die() { printf '[ws-product-deploy] ERROR: %s\n' "$*" >&2; exit 1; }

cd "$REPO"
log "repo=$REPO"

if ! command -v docker >/dev/null; then die "docker missing — run ws-bootstrap.sh first"; fi
bash "$REPO/ops/campus-doctor.sh" >/dev/null || die "campus-doctor failed — fix infra before product deploy"

log "git pull (Forgejo origin)…"
if [[ "${SHINRAI_SKIP_GIT_PULL:-}" != "1" ]]; then
  git pull --ff-only origin main
else
  log "SHINRAI_SKIP_GIT_PULL=1 — skipping git pull"
fi

# ── deploy secrets (.env) ───────────────────────────────────────────────────
mkdir -p "$(dirname "$ENV_FILE")"
if [[ ! -f "$ENV_FILE" ]]; then
  cp "$REPO/deploy/product/.env.example" "$ENV_FILE"
  chmod 600 "$ENV_FILE" 2>/dev/null || true
fi
# Auto-export mode plus a plain source exported EVERY value in product.env into
# therefore into every child process it spawns. Load it as DATA instead:
# assignments are literal, the export bit is cleared, and the file's custody
# (0600, regular file, non-symlink, trusted parents), the operator contract,
# and all four runtime ports are validated before anything else runs.
# Restored from 25779662^ (auth boundary).
shinrai_load_core_compose_contract "$ENV_FILE" || die "unsafe Core env/bootstrap contract rejected"
# Compose interpolates this host path before container startup. Older WS env
# files predate the variable, but the credential file already lives here.
export CLOUDFLARED_CREDENTIALS_FILE="${CLOUDFLARED_CREDENTIALS_FILE:-/home/dev/.shinrai/cloudflared-credentials.json}"
[[ -f "$CLOUDFLARED_CREDENTIALS_FILE" ]] || die "cloudflared credentials missing: $CLOUDFLARED_CREDENTIALS_FILE"

gen_hex() { openssl rand -hex 32; }

if [[ "${SUPABASE_JWT_SECRET:-}" == change-me-jwt-secret-min-32-chars ]] || [[ -z "${SUPABASE_JWT_SECRET:-}" ]]; then
  SUPABASE_JWT_SECRET="$(gen_hex)"
  shinrai_upsert_env_value "$ENV_FILE" SUPABASE_JWT_SECRET "$SUPABASE_JWT_SECRET" \n    || die "failed to persist SUPABASE_JWT_SECRET"
  log "generated SUPABASE_JWT_SECRET"
fi
if [[ "${SHINRAI_MOAT_SECRET:-}" == change-me-moat-secret-32bytes-minimum!! ]] || [[ -z "${SHINRAI_MOAT_SECRET:-}" ]]; then
  SHINRAI_MOAT_SECRET="$(gen_hex)"
  shinrai_upsert_env_value "$ENV_FILE" SHINRAI_MOAT_SECRET "$SHINRAI_MOAT_SECRET" \n    || die "failed to persist SHINRAI_MOAT_SECRET"
  log "generated SHINRAI_MOAT_SECRET"
fi
# ── operator bootstrap: the ONLY principal that may hold a password session ──
#
# Custody is a bounded file, not an env value. `product.env` and Compose carry only the
# PATH; the secret itself never enters the environment of any process but core-be, which
# receives it as a read-only mount. An env var would be visible in `docker inspect`, in
# `ps` for anything sharing the namespace, and in every crash dump that serialises the
# environment — none of which is true of a 0600 file.
#
# First deploy generates one. There is no default and no fallback credential: a BE that
# cannot read this file refuses to boot rather than coming up with some other way in.
OPERATOR_PASSWORD_FILE="${SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE:-$(dirname "$ENV_FILE")/operator-password}"
if [[ ! -f "$OPERATOR_PASSWORD_FILE" ]]; then
  (umask 077 && gen_hex > "$OPERATOR_PASSWORD_FILE")
  log "generated operator bootstrap password → $OPERATOR_PASSWORD_FILE (0600, print it once to hand over)"
fi
chmod 600 "$OPERATOR_PASSWORD_FILE" 2>/dev/null || true
# Validated before anything mounts it. A symlink could be repointed at another file after
# review, and a group- or world-readable secret is not a secret — both fail closed here
# rather than at the first login attempt.
[[ -L "$OPERATOR_PASSWORD_FILE" ]] && die "operator password file must be a regular file, not a symlink: $OPERATOR_PASSWORD_FILE"
[[ -f "$OPERATOR_PASSWORD_FILE" ]] || die "operator password file missing: $OPERATOR_PASSWORD_FILE"
[[ -s "$OPERATOR_PASSWORD_FILE" ]] || die "operator password file is empty: $OPERATOR_PASSWORD_FILE"
OPERATOR_FILE_MODE="$(stat -c '%a' "$OPERATOR_PASSWORD_FILE" 2>/dev/null || echo 600)"
if [[ "$OPERATOR_FILE_MODE" != "600" ]]; then
  # The chmod above already ran, so reaching here means the mode did not stick. On ext4
  # that is a genuinely group/world-readable secret. On a Windows mount (`/mnt/*`, drvfs)
  # POSIX modes are emulated and chmod is a no-op — the file cannot be secured there at
  # all, which is a worse answer, not a reason to skip the check.
  die "operator password file is $OPERATOR_FILE_MODE, not 0600: $OPERATOR_PASSWORD_FILE
  chmod already ran and did not take. If this path is under /mnt/ it is a Windows mount
  where POSIX modes are not enforced — move the secret onto the WSL filesystem:
      SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE=/home/dev/.shinrai/operator-password"
fi

if [[ -z "${SHINRAI_OPERATOR_BOOTSTRAP_EMAIL:-}" ]]; then
  die "SHINRAI_OPERATOR_BOOTSTRAP_EMAIL is unset in $ENV_FILE.
  This is the operator identity that owns the deployment — there is no default, because a
  default operator address is a default account. Set it, then re-run:
      echo 'SHINRAI_OPERATOR_BOOTSTRAP_EMAIL=you@yourdomain' >> $ENV_FILE
  On first boot every other account is disabled and this becomes the only password login."
fi
if ! grep -q '^SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE=' "$ENV_FILE" 2>/dev/null; then
  echo "SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE=${OPERATOR_PASSWORD_FILE}" >> "$ENV_FILE"
fi
export SHINRAI_OPERATOR_BOOTSTRAP_EMAIL
export SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE="$OPERATOR_PASSWORD_FILE"
log "operator bootstrap: ${SHINRAI_OPERATOR_BOOTSTRAP_EMAIL} (secret file $OPERATOR_PASSWORD_FILE, 0600)"

if [[ -z "${SHINRAI_RUNTIME_SERVICE_KEY:-}" ]] || [[ "${SHINRAI_RUNTIME_SERVICE_KEY:-}" == change-me-* ]]; then
  SHINRAI_RUNTIME_SERVICE_KEY="$(gen_hex)"
  if grep -q '^SHINRAI_RUNTIME_SERVICE_KEY=' "$ENV_FILE"; then
    shinrai_upsert_env_value "$ENV_FILE" SHINRAI_RUNTIME_SERVICE_KEY "$SHINRAI_RUNTIME_SERVICE_KEY" \n    || die "failed to persist SHINRAI_RUNTIME_SERVICE_KEY"
  else
    echo "SHINRAI_RUNTIME_SERVICE_KEY=${SHINRAI_RUNTIME_SERVICE_KEY}" >> "$ENV_FILE"
  fi
  log "generated SHINRAI_RUNTIME_SERVICE_KEY (runtime read channel)"
fi
export SHINRAI_RUNTIME_SERVICE_KEY
# ── operator bootstrap contract (the ONLY way an account exists) ────────────
# There is no committed demo credential and no public signup. core-be provisions
# exactly one password principal from these two values and fails closed without
# them, so validate the whole contract here rather than letting the container
# crash-loop. The secret is never echoed, never logged, and never enters an env
# value — only its path travels, and compose binds it read-only.
# shellcheck source=lib/ws-product-env.sh
source "$REPO/ops/lib/ws-product-env.sh"
[[ -n "${SHINRAI_OPERATOR_BOOTSTRAP_EMAIL:-}" ]] \
  || die "SHINRAI_OPERATOR_BOOTSTRAP_EMAIL is required in $ENV_FILE (no default operator exists)"
[[ -n "${SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE:-}" ]] \
  || die "SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE is required in $ENV_FILE (0600 regular file, 11-256 chars)"
shinrai_validate_bootstrap_secret "$SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE" \
  || die "operator bootstrap secret rejected: $SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE"
export SHINRAI_OPERATOR_BOOTSTRAP_EMAIL SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE
log "auth: operator bootstrap contract validated (secret not logged)"

CLOUDFLARED_CONFIG_FILE="${CLOUDFLARED_CONFIG_FILE:-$(dirname "$ENV_FILE")/cloudflared-config.yml}"
shinrai_render_cloudflared_config "$CLOUDFLARED_CONFIG_FILE" \
  || die "cloudflared config render rejected"
export CLOUDFLARED_CONFIG_FILE
log "cloudflared config → $CLOUDFLARED_CONFIG_FILE"

RUNTIME_PORT_CORPORATE="${RUNTIME_PORT_CORPORATE:-8801}"
RUNTIME_PORT_EDUCATION="${RUNTIME_PORT_EDUCATION:-8802}"
# Option B fast-lane runtimes (qwopus-orchestrated web-research turns).
RUNTIME_PORT_CORPORATE_FAST="${RUNTIME_PORT_CORPORATE_FAST:-8803}"
RUNTIME_PORT_EDUCATION_FAST="${RUNTIME_PORT_EDUCATION_FAST:-8804}"

# ── hermes venv bootstrap ───────────────────────────────────────────────────
# /mnt/d is drvfs — setuptools cannot write egg-info there. Mirror hermes to
# native ext4 ($HOME/.shinrai/hermes-src) before uv sync.
HERMES_DIR="$REPO/projects/shinrai/agents/hermes"
HERMES_SRC="${SHINRAI_HERMES_SRC:-$HOME/.shinrai/hermes-src}"
HERMES_VENV="${SHINRAI_HERMES_VENV:-$HOME/.shinrai/hermes-venv}"
HERMES_STAMP="$HERMES_SRC/.sync-stamp"

hermes_src_stale() {
  [[ ! -f "$HERMES_STAMP" ]] && return 0
  [[ "$HERMES_DIR/pyproject.toml" -nt "$HERMES_STAMP" ]] && return 0
  [[ "$HERMES_DIR/uv.lock" -nt "$HERMES_STAMP" ]] && return 0
  return 1
}

need_hermes_sync=false
if [[ ! -x "$HERMES_VENV/bin/python" ]]; then need_hermes_sync=true; fi
if hermes_src_stale; then
  log "syncing hermes source → $HERMES_SRC (native ext4 — drvfs cannot build)…"
  if ! command -v uv >/dev/null; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
  fi
  export PATH="$HOME/.local/bin:$PATH"
  export UV_LINK_MODE=copy
  mkdir -p "$HERMES_SRC"
  rsync -a --delete \
    --exclude '.venv' --exclude '*.egg-info' --exclude '__pycache__' --exclude '.pytest_cache' \
    "$HERMES_DIR/" "$HERMES_SRC/"
  touch "$HERMES_STAMP"
  need_hermes_sync=true
fi

if [[ "$need_hermes_sync" == true ]]; then
  log "bootstrapping hermes venv at $HERMES_VENV (may take several minutes on first run)…"
  export PATH="${HOME}/.local/bin:${PATH:-}"
  export UV_LINK_MODE=copy
  cd "$HERMES_SRC"
  if [[ ! -x "$HERMES_VENV/bin/python" ]]; then
    UV_PROJECT_ENVIRONMENT="$HERMES_VENV" uv venv
  fi
  UV_PROJECT_ENVIRONMENT="$HERMES_VENV" uv sync --extra messaging --no-editable
  cd "$REPO"
fi
export SHINRAI_HERMES_VENV="$HERMES_VENV"

# ── JS render lane (optional, on-prem headless chromium) ────────────────────
# OFF by default. When SHINRAI_BROWSER_RENDER=1, ensure Playwright + chromium are
# present in the hermes venv. Idempotent + run EVERY deploy so a `uv sync` prune
# (which only keeps locked deps) can't silently disable the lane. The render lane
# itself is SSRF-hardened + only fires when a static fetch came back thin.
if [[ "${SHINRAI_BROWSER_RENDER:-}" == "1" ]]; then
  if ! "$HERMES_VENV/bin/python" -c "import playwright" 2>/dev/null; then
    log "installing Playwright into the hermes venv (render lane)…"
    # the hermes venv is a `uv venv` — it has NO pip; install via uv pip.
    export PATH="$HOME/.local/bin:$PATH"; export UV_LINK_MODE=copy
    uv pip install --python "$HERMES_VENV/bin/python" playwright || log "WARN: playwright install failed — render lane stays off"
  fi
  if "$HERMES_VENV/bin/python" -c "import playwright" 2>/dev/null; then
    # chromium browser binary (idempotent; ~150MB first time). PLAYWRIGHT_BROWSERS_PATH
    # defaults to ~/.cache/ms-playwright — persisted on the ext4 home.
    "$HERMES_VENV/bin/python" -m playwright install chromium >/dev/null 2>&1 \
      && log "render lane ready (Playwright + chromium)" \
      || log "WARN: 'playwright install chromium' failed — render lane stays off"
  fi
fi

# research toolset backend (loopback searxng; deploy/searxng compose)
export SEARXNG_URL="${SHINRAI_SEARXNG_URL:-http://127.0.0.1:8230}"

# Behavioural allowlist for the hermes child (restored with the FD handoff
# above). Only non-secret topology crosses into the runtime, even when product
# credentials are exported in this shell.
SHINRAI_FASTLANE_URL="${SHINRAI_FASTLANE_URL:-http://127.0.0.1:8004/v1}"
SHINRAI_GENIUS_MODEL="${SHINRAI_GENIUS_MODEL:-shinrai-genius}"
SHINRAI_FASTLANE_MODEL="${SHINRAI_FASTLANE_MODEL:-shinrai-fast}"
shinrai_build_runtime_child_env
# fast-lane synthesis endpoint (the Gemma E4B doc/vision llama-server on :8004;
# web_research synthesizes cited answers here). Unset → web_research falls back
# to returning sources for the agent to synthesize itself.
export SHINRAI_FASTLANE_URL="${SHINRAI_FASTLANE_URL:-${AI_GATEWAY_URL:-http://127.0.0.1:8004/v1}}"
export SHINRAI_GENIUS_MODEL="$GENIUS_MODEL"
export SHINRAI_FASTLANE_MODEL="$FASTLANE_MODEL"

# Legacy direct-Qwopus launcher remains opt-in for older WS images. The current
# topology routes fast/basic calls through the shared :8090 AI gateway.
if [[ "${SHINRAI_SKIP_QWOPUS:-}" != "1" ]]; then
  if [[ "${SHINRAI_START_LEGACY_QWOPUS:-0}" == "1" ]]; then
    bash "$REPO/ops/ws-qwopus-fastlane.sh" || log "WARN: legacy qwopus fast-lane not up — surfaces fall back to genius"
  fi
fi

# ── hermes runtime homes + api_server processes ─────────────────────────────
shinrai_hermes_deploy_products || die "hermes product list rejected"
mkdir -p "$RUNTIME_ROOT" "$LOG_DIR"
for _product in "${SHINRAI_HERMES_PRODUCTS[@]}"; do
  mkdir -p "$RUNTIME_ROOT/$_product"
done
MK_HOME="$REPO/projects/shinrai/agents/runtime/mk-home.sh"
RUN_API="$REPO/projects/shinrai/agents/runtime/run-api-server.sh"

# start_runtime <product> <port> [label] [model_url] [model_name]
#   product   = corporate|education (drives mk-home toolsets + Edu⟂Corp separation)
#   label     = home/key/pid/log identity (default=product; fast lane = <product>-fast)
#   model_url = the on-prem AI gateway endpoint (default=$GENIUS_URL)
#   model_name = the gateway model alias to request.
start_runtime() {
  local product="${1:?product required}"
  local port="${2:?port required}"
  local label="${3:-$product}"
  local model_url="${4:-$GENIUS_URL}"
  local model_name="${5:-$GENIUS_MODEL}"
  local home="$RUNTIME_ROOT/$label"
  local key_var="RUNTIME_KEY_$(printf '%s' "$label" | tr '[:lower:]-' '[:upper:]_')"
  local key="${!key_var:-}"
  mkdir -p "$home"

  if [[ -z "$key" ]]; then
    # mk-home has required EXACTLY 5 non-secret args + secrets on FDs 3/4/5
    # since d5734852. 25779662 reverted this caller to the old 8-arg form, so
    # every mint here has died on `expected 5 nonsecret arguments` since
    # 2026-07-22. Restored from 25779662^: secrets on FDs, never in argv.
    key="$(env -i "${SHINRAI_RUNTIME_CHILD_ENV[@]}"       "SHINRAI_RUNTIME_BIND_HOST=${SHINRAI_RUNTIME_BIND_HOST:-0.0.0.0}"       "SHINRAI_CORE_INTERNAL_URL=${SHINRAI_CORE_INTERNAL_URL:-http://127.0.0.1:3001/internal/read}"       bash "$MK_HOME" "$home" "$product" "$model_url" "$port" "$model_name"       3<<<"" 4<<<"${SHINRAI_MOAT_SECRET:-}" 5<<<"${SHINRAI_RUNTIME_SERVICE_KEY:-}")"
    shinrai_upsert_env_value "$ENV_FILE" "$key_var" "$key"       || die "failed to persist $key_var"
    log "minted runtime key for $label → $key_var"
  else
    env -i "${SHINRAI_RUNTIME_CHILD_ENV[@]}"       "SHINRAI_RUNTIME_BIND_HOST=${SHINRAI_RUNTIME_BIND_HOST:-0.0.0.0}"       "SHINRAI_CORE_INTERNAL_URL=${SHINRAI_CORE_INTERNAL_URL:-http://127.0.0.1:3001/internal/read}"       bash "$MK_HOME" "$home" "$product" "$model_url" "$port" "$model_name"       3<<<"$key" 4<<<"${SHINRAI_MOAT_SECRET:-}" 5<<<"${SHINRAI_RUNTIME_SERVICE_KEY:-}" >/dev/null
  fi

  if curl -fsS "http://127.0.0.1:${port}/health" >/dev/null 2>&1; then
    log "runtime $label already healthy on :$port"
    return
  fi

  # Stale gateway from a prior failed deploy (broken venv, drvfs lock files).
  if [[ -f "$RUNTIME_ROOT/${label}.pid" ]]; then
    old_pid="$(cat "$RUNTIME_ROOT/${label}.pid" 2>/dev/null || true)"
    [[ -n "$old_pid" ]] && kill "$old_pid" 2>/dev/null || true
    rm -f "$RUNTIME_ROOT/${label}.pid"
  fi
  rm -f "$home/gateway.pid" "$home/gateway.lock"

  log "starting hermes api_server ($label) on :$port (model=$model_name @ $model_url)…"
  # The gateway inherits the SAME behavioural allowlist as every other hermes
  # child: only non-secret topology crosses. The ad-hoc per-variable env form
  # passed this shell's whole environment through (product credentials
  # included) and set one variable on top. SHINRAI_HERMES_VENV is already IN
  # the allowlist, so nothing is lost. Restored from 25779662^.
  nohup env -i "${SHINRAI_RUNTIME_CHILD_ENV[@]}" \
    bash "$RUN_API" "$home" >>"$LOG_DIR/${label}.log" 2>&1 &
  echo $! > "$RUNTIME_ROOT/${label}.pid"
  for _ in $(seq 1 60); do
    if curl -fsS "http://127.0.0.1:${port}/health" >/dev/null 2>&1; then
      log "runtime $label healthy"
      return
    fi
    sleep 2
  done
  die "runtime $label failed to become healthy — see $LOG_DIR/${label}.log"
}

# shellcheck disable=SC1090
# Export ALL product.env vars to the runtime children (SHINRAI_GENIUS_URL, etc.).
# The gateways inherit the deploy shell's env, so SEARXNG_URL / SHINRAI_FASTLANE_URL
# / SHINRAI_GENIUS_URL (the web_research lane) reach the runtime — matching the
# manual restart path in ops/ws-runtime-restart.sh.
# Re-read after minting; loaded as data, validated, never exported.
shinrai_load_core_compose_contract "$ENV_FILE" || die "unsafe Core env/bootstrap contract rejected"

# ROOT-CAUSED 2026-06-15: start_runtime() has an "already healthy → return"
# shortcut. On a code-only redeploy that left a STALE gateway alive running
# pre-deploy runtime code WITHOUT the current env — web_research was dead because
# the surviving Jun14 gateway never received SEARXNG_URL ("searxng_unconfigured").
# Always restart the gateways on deploy so they pick up the latest CODE + env.
log "restarting hermes gateways (fresh code+env)…"
if command -v sudo >/dev/null 2>&1; then
  sudo pkill -f "hermes_cli.main gateway" 2>/dev/null || true
else
  pkill -f "hermes_cli.main gateway" 2>/dev/null || true
fi
sleep 3
for _product in "${SHINRAI_HERMES_PRODUCTS[@]}"; do
  rm -f "$RUNTIME_ROOT/${_product}/gateway.pid" "$RUNTIME_ROOT/${_product}/gateway.lock" 2>/dev/null || true
done

for _product in "${SHINRAI_HERMES_PRODUCTS[@]}"; do
  _port_var="RUNTIME_PORT_$(printf '%s' "$_product" | tr '[:lower:]' '[:upper:]')"
  start_runtime "$_product" "${!_port_var}"
done

# Option B (founder 2026-06-15): fast-lane runtimes orchestrate web-research
# turns (the BE routes web_enabled→fast; non-web stays on the genius). Same homes
# (toolsets/moat/separation) but model=$FASTLANE_MODEL via the AI gateway. Skip gracefully if down
# (the BE's runtimeFor falls back to the genius runtime → web turns still work).
FASTLANE_CHAT_URL="${SHINRAI_FASTLANE_URL:-$AI_GATEWAY_URL}"
if curl -fsS "${FASTLANE_CHAT_URL%/}/models" >/dev/null 2>&1; then
  for _product in "${SHINRAI_HERMES_PRODUCTS[@]}"; do
    _fast_var="RUNTIME_PORT_$(printf '%s' "$_product" | tr '[:lower:]' '[:upper:]')_FAST"
    start_runtime "$_product" "${!_fast_var}" "${_product}-fast" "$FASTLANE_CHAT_URL" "$FASTLANE_MODEL"
  done
else
  log "fast lane ($FASTLANE_CHAT_URL) not reachable — skipping fast runtimes (web turns fall back to the genius)"
fi

# ── container→runtime bridges ───────────────────────────────────────────────
# Runtimes bind 127.0.0.1 only (never the LAN/tailnet). core-be (container) reaches
# them via host.docker.internal → the docker-bridge gateway, so we bridge gateway:PORT
# → loopback with socat (runtimes stay key-gated; the bridge is docker-internal, not
# LAN-exposed). ROOT-CAUSED 2026-06-15: these were UN-SCRIPTED manual procs (genius
# ports only) — the Option B fast lane had no bridge → core-be got "fetch failed" on
# web turns, and a reboot would have silently broken even the genius runtimes. Now
# scripted + idempotent for every runtime port.
HOST_GW="${SHINRAI_DOCKER_HOST_GATEWAY:-172.17.0.1}"
ensure_bridge() {
  local port="$1"
  if ss -tlnp 2>/dev/null | grep -q "${HOST_GW}:${port} "; then return; fi
  if ! command -v socat >/dev/null; then log "WARN: socat missing — cannot bridge :$port to the container (install socat)"; return; fi
  setsid nohup socat "TCP-LISTEN:${port},bind=${HOST_GW},fork,reuseaddr" "TCP:127.0.0.1:${port}" >/dev/null 2>&1 < /dev/null &
  log "bridged ${HOST_GW}:${port} → 127.0.0.1:${port} (container reachability)"
}
for _product in "${SHINRAI_HERMES_PRODUCTS[@]}"; do
  _port_var="RUNTIME_PORT_$(printf '%s' "$_product" | tr '[:lower:]' '[:upper:]')"
  _fast_var="RUNTIME_PORT_$(printf '%s' "$_product" | tr '[:lower:]' '[:upper:]')_FAST"
  ensure_bridge "${!_port_var}"
  ensure_bridge "${!_fast_var}"
done
ensure_bridge "${SHINRAI_FASTLANE_PORT:-8004}"
# Factory VLM eval lanes (127.0.0.1 bind) — factory container reaches via host.docker.internal.
if [[ "${FACTORY_VISION_BACKEND:-gemma}" == "genie" ]]; then
  ensure_bridge "${FACTORY_GENIE_PORT:-8008}"
fi
if [[ "${FACTORY_VISION_BACKEND:-}" == "ernie" ]]; then
  ensure_bridge "${FACTORY_ERNIE_PORT:-8007}"
fi

# ── docker product stack ────────────────────────────────────────────────────
log "building + starting product compose (gbrain, core-be, core-fe)…"
# Through the canonical helper: it re-validates env/bootstrap custody right
# before exec and starts Compose from an empty environment (auth boundary).
shinrai_core_compose "$ENV_FILE" "$REPO/deploy/product/docker-compose.yml" build
# ROOT-CAUSED 2026-06-12: the "stale image" incidents were the /mnt/d REPO
# default above, not layer cache. FE keeps --no-cache per the standing Next
# stale-bundle gotcha; BE builds normally.
shinrai_core_compose "$ENV_FILE" "$REPO/deploy/product/docker-compose.yml" build --no-cache core-fe
shinrai_core_compose "$ENV_FILE" "$REPO/deploy/product/docker-compose.yml" up -d
# Force-recreate core-be so GOOGLE_OAUTH_* / RUNTIME_KEY_* edits in product.env
# reach the container (plain `up -d` can leave a stale env from an earlier boot).
shinrai_core_compose "$ENV_FILE" "$REPO/deploy/product/docker-compose.yml" up -d --force-recreate --no-deps core-be

# ── ingest sidecar (refresh if compose present) ─────────────────────────────
if [[ -f "$REPO/projects/shinrai/ingest/docker-compose.yml" ]]; then
  log "ensuring ingest sidecar is up…"
  docker compose -f "$REPO/projects/shinrai/ingest/docker-compose.yml" up -d --build
fi

# ── FACTORY vision server (Gemma-4 12B + mmproj on :8005) ───────────────────
# Sketch extraction needs multimodal; the BE genius on :8003 is text-only.
if [[ -x "$REPO/ops/ws-factory-vision-12b.sh" ]]; then
  FACTORY_VISION_PORT="${SHINRAI_FACTORY_VISION_PORT:-8005}"
  if curl -sf "http://127.0.0.1:${FACTORY_VISION_PORT}/v1/models" >/dev/null 2>&1; then
    log "FACTORY vision server already up on :${FACTORY_VISION_PORT}"
  else
    log "starting FACTORY 12B vision server on :${FACTORY_VISION_PORT}…"
    bash "$REPO/ops/ws-factory-vision-12b.sh" \
      || log "WARN: FACTORY vision server failed — sketch uploads need multimodal :${FACTORY_VISION_PORT}"
  fi
fi

# ── ASR sidecar (meeting recordings → transcribe) ───────────────────────────
if [[ -f "$REPO/projects/shinrai/asr/docker-compose.yml" ]]; then
  if [[ -x "$REPO/ops/ws-asr-models-stage.sh" ]]; then
    bash "$REPO/ops/ws-asr-models-stage.sh" || log "WARN: ASR model staging incomplete — recordings may fail until models land"
  fi
  if [[ -f "$REPO/ops/ws-asr-stage.sh" ]]; then
    bash "$REPO/ops/ws-asr-stage.sh" || true
  fi
  log "ensuring ASR sidecar is up…"
  docker compose -f "$REPO/projects/shinrai/asr/docker-compose.yml" up -d --build
fi

log "running product smoke…"
bash "$REPO/ops/ws-product-smoke.sh"

log "DONE — product stack live on loopback:"
log "  FE  http://127.0.0.1:3137"
log "  BE  http://127.0.0.1:3001/health"
log "  Brain http://127.0.0.1:8210/health"
log "  Ingest http://127.0.0.1:8209/health"
log "  ASR   http://127.0.0.1:8211/health"
log "Mac: ssh -L 3137:127.0.0.1:3137 shristyverse-win (then open http://127.0.0.1:3137/login)"
