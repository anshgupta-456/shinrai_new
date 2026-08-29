#!/usr/bin/env bash
# ws-runtime-restart.sh — restart licensed hermes runtime gateways on the WS.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Encodes the two lessons that cost a live outage on 2026-06-12:
# - SHINRAI_HERMES_VENV must point at the WS venv (~/.shinrai/hermes-venv);
#   run-api-server.sh's in-tree default does not exist on the WS.
# - setsid + </dev/null is the ONLY detach that survives ssh+wsl session
#   teardown (plain nohup children die with the wsl relay).
# Run ON the WS:  bash ops/ws-runtime-restart.sh
# Licensed homes follow SHINRAI_PRODUCTS / SHINRAI_ALLOWED_PRODUCTS (same as resync).
set -euo pipefail
die() { printf '[ws-runtime-restart] ERROR: %s
' "$*" >&2; exit 1; }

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

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
RUN_API="$REPO/projects/shinrai/agents/runtime/run-api-server.sh"
RUNTIME_ROOT="${SHINRAI_RUNTIME_ROOT:-$HOME/.shinrai/runtime}"
LOGS="$RUNTIME_ROOT/logs"
export SHINRAI_HERMES_VENV="${SHINRAI_HERMES_VENV:-$HOME/.shinrai/hermes-venv}"

# Prefer the full resync (key sync + licensed gateways + core-be) when available.
# Delegate through a clean CONTROL environment: only repo/env/runtime paths and
# the bind host cross, never this shell's inherited product credentials.
# Reviewed form, 25779662^.
RESYNC="$REPO/ops/ws-runtime-resync.sh"
if [[ -x "$RESYNC" ]]; then
  shinrai_build_runtime_control_env "$REPO" "${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}" "$RUNTIME_ROOT" "${SHINRAI_HERMES_VENV:-$HOME/.shinrai/hermes-venv}" "${SHINRAI_RUNTIME_BIND_HOST:-}"
  exec env -i "${SHINRAI_RUNTIME_CONTROL_ENV[@]}" bash "$RESYNC"
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}"
# Auto-export mode plus a plain source exported EVERY value in product.env into
# therefore into every child process it spawns. Load it as DATA instead:
# assignments are literal, the export bit is cleared, and the file's custody
# (0600, regular file, non-symlink, trusted parents), the operator contract,
# and all four runtime ports are validated before anything else runs.
# Restored from 25779662^ (auth boundary).
if [[ -f "$ENV_FILE" ]]; then
  shinrai_load_core_compose_contract "$ENV_FILE" || die "unsafe Core env/bootstrap contract rejected"
fi
# shellcheck source=lib/ws-product-env.sh
source "$SCRIPT_DIR/lib/ws-product-env.sh"
shinrai_runtime_resync_products || { echo "hermes product list rejected" >&2; exit 1; }

mkdir -p "$LOGS"
if command -v sudo >/dev/null 2>&1; then
  sudo pkill -f "hermes_cli.main gateway" 2>/dev/null || true
else
  pkill -f "hermes_cli.main gateway" 2>/dev/null || true
fi
sleep 2
for product in "${SHINRAI_RUNTIME_PRODUCTS[@]}"; do
  for label in "$product" "${product}-fast"; do
    [[ -f "$RUNTIME_ROOT/$label/.env" ]] || continue
    rm -f "$RUNTIME_ROOT/$label/gateway.pid" "$RUNTIME_ROOT/$label/gateway.lock"
  # The gateway inherits the SAME behavioural allowlist as every other hermes
  # child: only non-secret topology crosses. The ad-hoc per-variable env form
  # passed this shell's whole environment through (product credentials
  # included) and set one variable on top. SHINRAI_HERMES_VENV is already IN
  # the allowlist, so nothing is lost. Restored from 25779662^.
    setsid nohup env -i "${SHINRAI_RUNTIME_CHILD_ENV[@]}" \
      bash "$RUN_API" "$RUNTIME_ROOT/$label" >> "$LOGS/$label.log" 2>&1 < /dev/null &
  done
done
sleep 10
for product in "${SHINRAI_RUNTIME_PRODUCTS[@]}"; do
  port="$(shinrai_runtime_port_for "$product")"
  printf ':%s %s\n' "$port" "$(curl -s -m 5 "http://127.0.0.1:$port/health" 2>/dev/null | head -c 60 || echo down)"
  [[ "$product" == "factory" ]] && continue
  fast="$(shinrai_runtime_port_for "${product}-fast")"
  printf ':%s %s\n' "$fast" "$(curl -s -m 5 "http://127.0.0.1:$fast/health" 2>/dev/null | head -c 60 || echo down)"
done
pgrep -af "hermes_cli.main gateway" | grep -cv grep || true
