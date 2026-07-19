#!/usr/bin/env bash
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
ATTESTATION_ROOT="${SHINRAI_MODEL_ATTESTATION_ROOT:-/home/dev/.shinrai/model-attestation}"
PRIVATE_ROOT="${SHINRAI_MODEL_ATTESTATION_PRIVATE_DIR:-$ATTESTATION_ROOT/private}"
PUBLIC_ROOT="${SHINRAI_MODEL_ATTESTATION_PUBLIC_DIR:-$ATTESTATION_ROOT/public}"
PRIVATE_KEY="${SHINRAI_MODEL_ATTESTATION_PRIVATE_KEY_FILE:-$PRIVATE_ROOT/ed25519-private.pem}"
PUBLIC_KEY="${SHINRAI_MODEL_ATTESTATION_PUBLIC_KEY_FILE:-$PUBLIC_ROOT/ed25519-public.pem}"
ATTESTATION="${SHINRAI_MODEL_RUNTIME_ATTESTATION_FILE:-$PUBLIC_ROOT/runtime-attestation.json}"
RUNTIME_ENV="${SHINRAI_MODEL_RUNTIME_ENV_FILE:-$ATTESTATION_ROOT/runtime.env}"
LOCK_FILE="${SHINRAI_MODEL_ATTESTATION_REFRESH_LOCK:-$ATTESTATION_ROOT/refresh.lock}"
LOCK_HELD="${SHINRAI_MODEL_ATTESTATION_LOCK_HELD:-0}"
REGISTRY="${SHINRAI_MODEL_REGISTRY:-$REPO/deploy/llm-stack/model-registry.json}"
GENERATOR="$REPO/ops/model-runtime-attestation.mjs"
VERIFY="$REPO/ops/ws-model-registry-verify.sh"
ENDPOINT="${SHINRAI_ATTESTED_GENIUS_UPSTREAM:-http://llm-genius:8080/v1}"
MODE="${1:-refresh}"

die() { printf '[ws-model-attestation] ERROR: %s\n' "$*" >&2; exit 1; }
log() { printf '[ws-model-attestation] %s\n' "$*"; }

command -v node >/dev/null || die "Node.js is required"
command -v docker >/dev/null || die "Docker is required"
command -v flock >/dev/null || die "flock is required"
[[ "$MODE" == "refresh" || "$MODE" == "verify" ]] || die "usage: $0 {refresh|verify}"
[[ -f "$GENERATOR" && ! -L "$GENERATOR" ]] || die "missing attestation generator"
[[ -x "$VERIFY" ]] || die "missing model registry verifier"
[[ "$ENDPOINT" == "http://llm-genius:8080/v1" ]] || die "umbrella attestation endpoint must be the isolated llm-genius service"
[[ "$ATTESTATION" != "$RUNTIME_ENV" && "$ATTESTATION" != "$PRIVATE_KEY" && "$ATTESTATION" != "$PUBLIC_KEY" ]] \
  || die "attestation output must not overlap another runtime-attestation file"
[[ "$RUNTIME_ENV" != "$PRIVATE_KEY" && "$RUNTIME_ENV" != "$PUBLIC_KEY" ]] \
  || die "runtime environment must not overlap an attestation key"

install -d -m 0700 "$ATTESTATION_ROOT" "$PRIVATE_ROOT"
install -d -m 0755 "$PUBLIC_ROOT"
if [[ "$LOCK_HELD" != "1" ]]; then
  exec 8>"$LOCK_FILE"
  flock -w 120 8 || die "another model-attestation refresh owns the lease"
fi
inspect_file=""
published=0
invalidate_outputs() { rm -f -- "$ATTESTATION" "$RUNTIME_ENV"; }
cleanup() {
  [[ -z "$inspect_file" ]] || rm -f -- "$inspect_file"
  if [[ "$MODE" == "refresh" && "$published" != "1" ]]; then invalidate_outputs; fi
}
trap cleanup EXIT

# Keep the previously verified lease visible while its replacement is built.
# Removing it before the model/hash checks finish creates a predictable proxy
# outage on every timer tick. A failed refresh still removes the final pair in
# cleanup, so a changed or unverifiable runtime fails closed.
[[ ! -L "$ATTESTATION" ]] || die "runtime attestation cannot be a symlink"
[[ ! -L "$RUNTIME_ENV" ]] || die "runtime environment cannot be a symlink"
"$VERIFY" production
inspect_file="$(mktemp "$ATTESTATION_ROOT/llm-genius-inspect.XXXXXX")"
docker inspect llm-genius >"$inspect_file"

if [[ "$MODE" == "verify" ]]; then
  [[ -f "$ATTESTATION" && ! -L "$ATTESTATION" ]] || die "missing regular runtime attestation"
  [[ -f "$PUBLIC_KEY" && ! -L "$PUBLIC_KEY" ]] || die "missing regular attestation public key"
  node "$GENERATOR" verify \
    --registry "$REGISTRY" \
    --inspect "$inspect_file" \
    --public-key "$PUBLIC_KEY" \
    --endpoint "$ENDPOINT" \
    --attestation "$ATTESTATION" >/dev/null
  log "signed container, image, command, and freshness match live Docker inspect"
  exit 0
fi

node "$GENERATOR" keys --private-key "$PRIVATE_KEY" --public-key "$PUBLIC_KEY"
# The generator fsyncs temporary files and atomically renames each one over its
# canonical target. All expensive registry and runtime checks have completed,
# so no temporary publication path can leak into the deployment environment.
node "$GENERATOR" attest \
  --registry "$REGISTRY" \
  --inspect "$inspect_file" \
  --private-key "$PRIVATE_KEY" \
  --public-key "$PUBLIC_KEY" \
  --endpoint "$ENDPOINT" \
  --attestation "$ATTESTATION" \
  --env "$RUNTIME_ENV"
node "$GENERATOR" verify \
  --registry "$REGISTRY" \
  --inspect "$inspect_file" \
  --public-key "$PUBLIC_KEY" \
  --endpoint "$ENDPOINT" \
  --attestation "$ATTESTATION" >/dev/null
published=1
log "signed healthy runtime contract: $ATTESTATION"
log "edition environment: $RUNTIME_ENV"
