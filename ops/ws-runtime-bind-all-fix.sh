#!/usr/bin/env bash
# ws-runtime-bind-all-fix.sh — remint licensed hermes homes on 0.0.0.0, then resync.
# Education-only / factory-only pins skip unused SKUs (same list as ws-runtime-resync.sh).
set -euo pipefail
die() { printf '[ws-runtime-bind-all-fix] ERROR: %s\n' "$*" >&2; exit 1; }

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
REPO="${SHINRAI_WS_ROOT:-$HOME/projects/shinrai-ws}"
ENV_FILE="${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}"
MK_HOME="$REPO/projects/shinrai/agents/runtime/mk-home.sh"
RUNTIME_ROOT="${SHINRAI_RUNTIME_ROOT:-$HOME/.shinrai/runtime}"
export SHINRAI_RUNTIME_BIND_HOST=0.0.0.0

[[ -f "$ENV_FILE" ]] || { echo "missing $ENV_FILE" >&2; exit 1; }
[[ -x "$MK_HOME" ]] || { echo "missing $MK_HOME" >&2; exit 1; }

# Auto-export mode plus a plain source exported EVERY value in product.env into
# therefore into every child process it spawns. Load it as DATA instead:
# assignments are literal, the export bit is cleared, and the file's custody
# (0600, regular file, non-symlink, trusted parents), the operator contract,
# and all four runtime ports are validated before anything else runs.
# Restored from 25779662^ (auth boundary).
shinrai_load_core_compose_contract "$ENV_FILE" || die "unsafe Core env/bootstrap contract rejected"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/ws-product-env.sh
source "$SCRIPT_DIR/lib/ws-product-env.sh"
shinrai_runtime_resync_products || { echo "hermes product list rejected" >&2; exit 1; }

pkill -f 'socat TCP-LISTEN:880[1-5],bind=172.17.0.1' 2>/dev/null || true

# This script used to re-mint every home itself with the old 8-positional-arg
# mk-home call — which has been dead since d5734852 made that contract strict,
# and which passed secrets in argv. resync already re-mints on the requested
# bind host, so delegate to it through a clean CONTROL environment (only paths
# and topology cross; no product credentials). Reviewed form, 25779662^.
RESYNC="$REPO/ops/ws-runtime-resync.sh"
[[ -x "$RESYNC" ]] || die "missing $RESYNC"
shinrai_build_runtime_control_env "$REPO" "$ENV_FILE" "$RUNTIME_ROOT" "${SHINRAI_HERMES_VENV:-$HOME/.shinrai/hermes-venv}" 0.0.0.0
exec env -i "${SHINRAI_RUNTIME_CONTROL_ENV[@]}" bash "$RESYNC"
