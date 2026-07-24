#!/usr/bin/env bash
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
COMPOSE="$REPO/deploy/standalone-extraction/docker-compose.yml"
RUNTIME_IMAGE="${SHINRAI_EXTRACTION_RUNTIME_IMAGE:-shinrai-model-proxy:ad59065a6cc3}"
MODE="${1:-all}"
PRODUCTS=(corporate education factory)
RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)-$$"
EVIDENCE_ROOT="${SHINRAI_EXTRACTION_EVIDENCE_ROOT:-/home/dev/.shinrai/standalone-extraction-evidence/$RUN_ID}"
SECRET_ROOT="$(mktemp -d)"
ACTIVE_PROJECT=""
RESTORE_VOLUME=""

die() { printf '[standalone-extraction] ERROR: %s\n' "$*" >&2; exit 1; }
log() { printf '[standalone-extraction] %s\n' "$*"; }

cleanup() {
  if [[ -n "$ACTIVE_PROJECT" && "$ACTIVE_PROJECT" == shinrai-extract-* ]]; then
    SHINRAI_EXTRACTION_PROJECT="$ACTIVE_PROJECT" \
      docker compose -p "$ACTIVE_PROJECT" -f "$COMPOSE" down --volumes --remove-orphans >/dev/null 2>&1 || true
  fi
  if [[ -n "$RESTORE_VOLUME" && "$RESTORE_VOLUME" == shinrai-extract-*-restore ]]; then
    docker volume rm "$RESTORE_VOLUME" >/dev/null 2>&1 || true
  fi
  rm -rf -- "$SECRET_ROOT"
}
trap cleanup EXIT

for command in docker node openssl git; do
  command -v "$command" >/dev/null || die "$command is required"
done
[[ "$MODE" == "all" || " ${PRODUCTS[*]} " == *" $MODE "* ]] || die "usage: $0 {all|corporate|education|factory}"
[[ -f "$COMPOSE" && ! -L "$COMPOSE" ]] || die "missing extraction Compose"
[[ "$(realpath -e -- "$REPO")" == "$REPO" ]] || die "source root must be canonical"
SOURCE_SHA="$(git -C "$REPO" rev-parse HEAD)"
[[ "$SOURCE_SHA" =~ ^[a-f0-9]{40}$ ]] || die "source SHA is invalid"
[[ -z "$(git -C "$REPO" status --porcelain=v1 --untracked-files=all)" ]] || die "standalone extraction requires a clean exact source root"
docker image inspect "$RUNTIME_IMAGE" >/dev/null || die "runtime image is not present locally: $RUNTIME_IMAGE"
[[ "$(docker image inspect "$RUNTIME_IMAGE" --format '{{json .Config.Volumes}}')" == "null" ]] || \
  die "runtime image declares implicit data volumes and cannot prove product isolation"
node "$REPO/ops/verify-shinrai-standalone-extraction.mjs"

umask 077
mkdir -p -- "$EVIDENCE_ROOT"
openssl genpkey -algorithm ED25519 -out "$SECRET_ROOT/identity-private.pem" >/dev/null 2>&1
openssl pkey -in "$SECRET_ROOT/identity-private.pem" -pubout -out "$SECRET_ROOT/identity-public.pem" >/dev/null 2>&1
openssl rand -hex 32 >"$SECRET_ROOT/operator-password"

selected=("${PRODUCTS[@]}")
[[ "$MODE" == "all" ]] || selected=("$MODE")
for product in "${selected[@]}"; do
  ACTIVE_PROJECT="shinrai-extract-${product}-${RUN_ID,,}"
  product_evidence="$EVIDENCE_ROOT/$product"
  mkdir -p -- "$product_evidence"
  export SHINRAI_EXTRACTION_PROJECT="$ACTIVE_PROJECT"
  export SHINRAI_EXTRACTION_PRODUCT="$product"
  export SHINRAI_EXTRACTION_RUNTIME_IMAGE="$RUNTIME_IMAGE"
  export SHINRAI_EXTRACTION_SOURCE_ROOT="$REPO"
  export SHINRAI_EXTRACTION_EVIDENCE_DIR="$product_evidence"
  export SHINRAI_EXTRACTION_HOST_UID="$(id -u)"
  export SHINRAI_EXTRACTION_HOST_GID="$(id -g)"
  export SHINRAI_EXTRACTION_SIGNING_PRIVATE_KEY_FILE="$SECRET_ROOT/identity-private.pem"
  export SHINRAI_EXTRACTION_ASSERTION_PUBLIC_KEY_FILE="$SECRET_ROOT/identity-public.pem"
  export SHINRAI_EXTRACTION_OPERATOR_PASSWORD_FILE="$SECRET_ROOT/operator-password"

  log "$product: starting fresh isolated identity and product containers"
  docker compose -p "$ACTIVE_PROJECT" -f "$COMPOSE" config --quiet
  if ! docker compose -p "$ACTIVE_PROJECT" -f "$COMPOSE" up \
    --detach --wait --wait-timeout 90 --pull never --no-build identity-issuer product-runtime; then
    docker compose -p "$ACTIVE_PROJECT" -f "$COMPOSE" logs --no-color \
      identity-issuer product-runtime >"$product_evidence/compose-failure.log" 2>&1 || true
    die "$product extraction containers failed to become healthy; see $product_evidence/compose-failure.log"
  fi
  docker compose -p "$ACTIVE_PROJECT" -f "$COMPOSE" run --rm --no-deps isolation-probe

  identity_id="$(docker compose -p "$ACTIVE_PROJECT" -f "$COMPOSE" ps --all --quiet identity-issuer)"
  runtime_id="$(docker compose -p "$ACTIVE_PROJECT" -f "$COMPOSE" ps --all --quiet product-runtime)"
  [[ -n "$identity_id" && -n "$runtime_id" ]] || die "$product containers are missing"
  identity_mounts="$(docker inspect "$identity_id" --format '{{range .Mounts}}{{println .Destination}}{{end}}')"
  runtime_mounts="$(docker inspect "$runtime_id" --format '{{range .Mounts}}{{println .Destination}}{{end}}')"
  [[ "$identity_mounts" == *"/var/lib/shinrai-identity"* && "$identity_mounts" != *"/var/lib/shinrai-product"* ]] || \
    die "$product identity mount boundary failed"
  [[ "$runtime_mounts" == *"/var/lib/shinrai-product"* && "$runtime_mounts" != *"/var/lib/shinrai-identity"* ]] || \
    die "$product domain mount boundary failed"

  log "$product: restarting the runtime and re-probing persistent product state"
  docker compose -p "$ACTIVE_PROJECT" -f "$COMPOSE" restart product-runtime >/dev/null
  runtime_status=""
  for _attempt in {1..60}; do
    runtime_status="$(docker inspect "$runtime_id" --format '{{.State.Health.Status}}')"
    [[ "$runtime_status" == "healthy" ]] && break
    sleep 1
  done
  [[ "$runtime_status" == "healthy" ]] || die "$product runtime did not recover after restart"
  docker compose -p "$ACTIVE_PROJECT" -f "$COMPOSE" run --rm --no-deps isolation-probe
  docker compose -p "$ACTIVE_PROJECT" -f "$COMPOSE" stop product-runtime >/dev/null

  product_volume="$(docker volume ls --quiet \
    --filter "label=com.docker.compose.project=$ACTIVE_PROJECT" \
    --filter "label=com.docker.compose.volume=product-data")"
  [[ -n "$product_volume" && "$product_volume" != *$'\n'* ]] || die "$product domain volume is ambiguous"
  docker run --rm --pull never --entrypoint node \
    --env SHINRAI_EXTRACTION_HOST_UID \
    --env SHINRAI_EXTRACTION_HOST_GID \
    --volume "$product_volume:/source:ro" \
    --volume "$product_evidence:/evidence" \
    "$RUNTIME_IMAGE" \
    -e 'const fs=require("node:fs"); const target="/evidence/domain.db.backup"; fs.copyFileSync("/source/domain.db", target); fs.chownSync(target, Number(process.env.SHINRAI_EXTRACTION_HOST_UID), Number(process.env.SHINRAI_EXTRACTION_HOST_GID)); fs.chmodSync(target, 0o600)'
  chmod 0600 "$product_evidence/domain.db.backup"
  RESTORE_VOLUME="${ACTIVE_PROJECT}-restore"
  docker volume create --label "shinrai.extraction.run=$RUN_ID" "$RESTORE_VOLUME" >/dev/null
  docker run --rm --pull never --entrypoint node \
    --volume "$RESTORE_VOLUME:/restore" \
    --volume "$product_evidence:/evidence:ro" \
    "$RUNTIME_IMAGE" \
    -e 'require("node:fs").copyFileSync("/evidence/domain.db.backup", "/restore/domain.db")'
  docker run --rm --pull never --entrypoint node \
    --env SHINRAI_EXTRACTION_HOST_UID \
    --env SHINRAI_EXTRACTION_HOST_GID \
    --volume "$REPO:/workspace:ro" \
    --volume "$RESTORE_VOLUME:/data:ro" \
    --volume "$product_evidence:/evidence" \
    "$RUNTIME_IMAGE" \
    /workspace/ops/standalone-extraction/restore-probe.mjs \
    "$product" /data/domain.db /evidence/runtime-probe.json /evidence/restore-probe.json

  docker compose -p "$ACTIVE_PROJECT" -f "$COMPOSE" down --volumes --remove-orphans >/dev/null
  docker volume rm "$RESTORE_VOLUME" >/dev/null
  RESTORE_VOLUME=""
  [[ -z "$(docker ps --all --quiet --filter "label=com.docker.compose.project=$ACTIVE_PROJECT")" ]] || \
    die "$product extraction containers remain after cleanup"
  ACTIVE_PROJECT=""
done

node "$REPO/ops/standalone-extraction/finalize-report.mjs" "$EVIDENCE_ROOT" "$SOURCE_SHA" "${selected[@]}"
log "generated drill containers and volumes were removed; evidence retained at $EVIDENCE_ROOT"
