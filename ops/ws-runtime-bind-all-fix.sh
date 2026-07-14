#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="${BASH_SOURCE[0]%/*}"
[[ "$SCRIPT_DIR" != "${BASH_SOURCE[0]}" ]] || SCRIPT_DIR=.
# shellcheck source=ops/lib/ws-product-env.sh
source "$SCRIPT_DIR/lib/ws-product-env.sh"
shinrai_reexec_clean_launcher "${BASH_SOURCE[0]}" "$@"
SCRIPT_DIR="$(cd -P -- "$SCRIPT_DIR" && pwd -P)"

REPO="${SHINRAI_WS_ROOT:-$HOME/projects/shinrai-ws}"
ENV_FILE="${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}"
RUNTIME_ROOT="${SHINRAI_RUNTIME_ROOT:-$HOME/.shinrai/runtime}"
HERMES_VENV="${SHINRAI_HERMES_VENV:-$HOME/.shinrai/hermes-venv}"
RESYNC="$REPO/ops/ws-runtime-resync.sh"

die() { printf '[runtime-bind-all] ERROR: %s\n' "$*" >&2; exit 1; }

[[ -x "$RESYNC" ]] || die "missing $RESYNC"
shinrai_load_core_compose_contract "$ENV_FILE" || die "unsafe Core env/bootstrap contract rejected"
shinrai_build_runtime_control_env "$REPO" "$ENV_FILE" "$RUNTIME_ROOT" "$HERMES_VENV" 0.0.0.0

exec env -i "${SHINRAI_RUNTIME_CONTROL_ENV[@]}" bash "$RESYNC"
