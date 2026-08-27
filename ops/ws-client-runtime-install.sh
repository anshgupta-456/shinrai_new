#!/usr/bin/env bash
# ws-client-runtime-install.sh — enable licensed shinrai-hermes@<sku> units.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Client-site replacement for WSL nohup/drvfs. Homes must already exist
# (run ws-runtime-resync.sh or ws-product-deploy.sh first).
# Education-only pin → only shinrai-hermes@education.
#
# Dry-run (prints unit names, no systemctl):
#   SHINRAI_SYSTEMD_DRY_RUN=1 bash ops/ws-client-runtime-install.sh
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-$HOME/projects/shinrai-ws}"
ENV_FILE="${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}"
UNIT_SRC="$REPO/ops/systemd/shinrai-hermes@.service"
UNIT_DST="/etc/systemd/system/shinrai-hermes@.service"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/ws-product-env.sh
source "$SCRIPT_DIR/lib/ws-product-env.sh"
shinrai_client_runtime_units || { echo "hermes product list rejected" >&2; exit 1; }

if [[ "${SHINRAI_SYSTEMD_DRY_RUN:-}" == "1" ]]; then
  printf '%s\n' "${SHINRAI_CLIENT_RUNTIME_UNITS[@]}"
  exit 0
fi

[[ -f "$UNIT_SRC" ]] || { echo "missing $UNIT_SRC" >&2; exit 1; }
[[ "$(id -u)" -eq 0 ]] || { echo "run as root to install systemd units" >&2; exit 1; }

install -m 0644 "$UNIT_SRC" "$UNIT_DST"
systemctl daemon-reload

for unit in "${SHINRAI_CLIENT_RUNTIME_UNITS[@]}"; do
  systemctl enable --now "${unit}.service"
  echo "enabled ${unit}.service"
done
