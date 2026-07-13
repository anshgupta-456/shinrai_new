#!/usr/bin/env bash
# Recreate core-be through the canonical Compose contract after env changes.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=ops/lib/ws-product-env.sh
source "$SCRIPT_DIR/lib/ws-product-env.sh"

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
ENV_FILE="${SHINRAI_PRODUCT_ENV:-$HOME/.shinrai/product.env}"
COMPOSE_FILE="$REPO/deploy/product/docker-compose.yml"

log() { printf '[ws-fix-be-env] %s\n' "$*"; }
die() {
  printf '[ws-fix-be-env] ERROR: %s\n' "$*" >&2
  printf '[ws-fix-be-env] Migrate with docs/AUTH-BOOTSTRAP.md, then rerun this Compose-only wrapper.\n' >&2
  exit 1
}

[[ -f "$COMPOSE_FILE" ]] || die "missing canonical Compose file: $COMPOSE_FILE"
command -v docker >/dev/null 2>&1 || die "docker is required"
docker compose version >/dev/null 2>&1 || die "Docker Compose is required"
shinrai_validate_product_env "$ENV_FILE" || die "unsafe product env rejected"

# shellcheck disable=SC1090
source "$ENV_FILE"
[[ -n "${SHINRAI_OPERATOR_BOOTSTRAP_EMAIL:-}" ]] || die "SHINRAI_OPERATOR_BOOTSTRAP_EMAIL is required"
[[ -n "${SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE:-}" ]] || die "SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE is required"
shinrai_validate_bootstrap_secret "$SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE" || die "unsafe operator bootstrap secret rejected"

CLOUDFLARED_CREDENTIALS_FILE="${CLOUDFLARED_CREDENTIALS_FILE:-/home/dev/.shinrai/cloudflared-credentials.json}" \
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" config --quiet \
  || die "canonical Compose contract did not render"

log "recreating core-be through canonical Compose"
CLOUDFLARED_CREDENTIALS_FILE="${CLOUDFLARED_CREDENTIALS_FILE:-/home/dev/.shinrai/cloudflared-credentials.json}" \
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" \
  up -d --force-recreate --no-deps core-be \
  || die "Compose core-be recreation failed"

mounts_json="$(docker inspect shinrai-core-be --format '{{json .Mounts}}')" \
  || die "cannot inspect recreated core-be"
node - "$mounts_json" "$SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE" <<'NODE' \
  || die "recreated core-be does not preserve the bootstrap mount contract"
const mounts = JSON.parse(process.argv[2]);
const expectedSource = process.argv[3];
const bootstrap = mounts.filter((mount) => mount.Destination === "/run/secrets/operator-bootstrap-password");
if (
    bootstrap.length !== 1
    || bootstrap[0].Type !== "bind"
    || bootstrap[0].RW !== false
    || bootstrap[0].Source !== expectedSource
) {
    process.exit(1);
}
NODE

log "core-be recreated with one read-only operator bootstrap mount"
