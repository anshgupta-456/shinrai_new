#!/usr/bin/env bash
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
ATTESTATION_ROOT="${SHINRAI_MODEL_ATTESTATION_ROOT:-/home/dev/.shinrai/model-attestation}"
LOCK_FILE="${SHINRAI_MODEL_ATTESTATION_REFRESH_LOCK:-$ATTESTATION_ROOT/refresh.lock}"
ATTESTER="$REPO/ops/ws-model-runtime-attestation.sh"

log() { printf '[model-attestation-refresh] %s\n' "$*"; }
die() { printf '[model-attestation-refresh] ERROR: %s\n' "$*" >&2; exit 1; }

for command in docker flock; do
  command -v "$command" >/dev/null || die "$command is required"
done
[[ -x "$ATTESTER" ]] || die "missing runtime attester"
install -d -m 0700 "$ATTESTATION_ROOT"
exec 9>"$LOCK_FILE"
flock -n 9 || { log "another refresh owns the lease"; exit 0; }

SHINRAI_MODEL_ATTESTATION_LOCK_HELD=1 "$ATTESTER" refresh
SHINRAI_MODEL_ATTESTATION_LOCK_HELD=1 "$ATTESTER" verify
log "fresh signed lease is atomically published; proxies reload it on every request"
