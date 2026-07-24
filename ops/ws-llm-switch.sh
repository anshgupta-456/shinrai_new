#!/usr/bin/env bash
# ws-llm-switch.sh - enforce the single SHINRAI chat-model topology.
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
WS_DEV_HOME="/home/dev"
CHAT_PORT="${SHINRAI_CHAT_PORT:-8003}"
ACTIVE_FILE="${SHINRAI_ACTIVE_LLM:-${WS_DEV_HOME}/.shinrai/active-llm}"

LLM_STACK_DIR="${SHINRAI_LLM_STACK_DIR:-$REPO/deploy/llm-stack}"
if [[ -n "${SHINRAI_LLM_ENV_FILE:-}" ]]; then
  LLM_ENV_FILE="$SHINRAI_LLM_ENV_FILE"
elif [[ -f "$LLM_STACK_DIR/.env" ]]; then
  LLM_ENV_FILE="$LLM_STACK_DIR/.env"
else
  # Immutable release worktrees intentionally exclude the protected runtime
  # environment. Resolve it from the canonical operator-owned checkout without
  # copying credentials into the release or weakening the exact-source boundary.
  LLM_ENV_FILE="${SHINRAI_HOST_LLM_ENV_FILE:-/home/dev/projects/shinrai-ws/deploy/llm-stack/.env}"
fi
GENIUS_CONTAINER="llm-genius"
REGISTRY_VERIFY="${SHINRAI_MODEL_REGISTRY_VERIFY:-$REPO/ops/ws-model-registry-verify.sh}"
RUNTIME_ATTEST="${SHINRAI_MODEL_RUNTIME_ATTEST_SCRIPT:-$REPO/ops/ws-model-runtime-attestation.sh}"

log() { printf '[ws-llm-switch] %s\n' "$*"; }
die() { printf '[ws-llm-switch] ERROR: %s\n' "$*" >&2; exit 1; }
command -v docker >/dev/null || die "docker missing"

# The old compose switch could start Genius, embeddings, and reranking together.
# Always execute the controller from this exact versioned checkout. A copied
# host wrapper can lag behind the registry and silently reintroduce retired
# runtime flags, so it is never the product switch's source of authority.
EXCLUSIVE_ROUTER="${SHINRAI_MODEL_ROUTER:-$REPO/ops/ws-exclusive-model-switch.sh}"
if [[ "${SHINRAI_ALLOW_LEGACY_MULTI_MODEL_SWITCH:-0}" != "1" ]]; then
  [[ -x "$EXCLUSIVE_ROUTER" ]] || die "exclusive GPU model controller is required"
fi

for factory_model in shinrai-factory-llm shinrai-factory-embed shinrai-factory-rerank; do
  if [[ "$(docker inspect "$factory_model" --format '{{.State.Running}}' 2>/dev/null || true)" == "true" ]]; then
    image="$(docker inspect "$factory_model" --format '{{.Config.Image}}')"
    [[ "$image" == "caddy:2-alpine" ]] || \
      die "standalone Factory model $factory_model is running; switch Factory to umbrella topology or stop it first"
  fi
done

wait_health() {
  local url="$1" label="$2"
  for _ in $(seq 1 120); do
    curl -fsS "$url" >/dev/null 2>&1 && return 0
    sleep 3
  done
  log "$label did not become healthy: $url"
  return 1
}

verify_runtime_containers() {
  local registry="$LLM_STACK_DIR/model-registry.json" expected_image actual_image command container
  expected_image="$(jq -er '.serving_runtime.image' "$registry")"
  for container in "$GENIUS_CONTAINER" llm-embed llm-rerank; do
    actual_image="$(docker inspect "$container" --format '{{.Config.Image}}')"
    [[ "$actual_image" == "$expected_image" ]] || die "effective $container image differs from registry"
  done
  command=" $(docker inspect "$GENIUS_CONTAINER" --format '{{join .Config.Cmd " "}}') "
  for required in \
    '/models/gemma-4/qualified/26b-a4b-compatible-2026-07-14/gemma-4-26B_q4_0-it.gguf' \
    '/models/gemma-4/qualified/26b-a4b-compatible-2026-07-14/gemma-4-26B-it-mmproj.gguf' \
    '--alias shinrai-genius' '-ngl 999' '-fa on' '-c 32768' '-np 20' '--cont-batching' '--kv-unified' \
    '-ctk turbo4' '-ctv turbo4' '-b 2048' '-ub 2048' '--cache-reuse 256' \
    '--reasoning-budget -1' '--temp 1.0' '--top-p 0.95' '--top-k 64' '--jinja' \
    '--chat-template-file /models/gemma-4/qualified/26b-a4b-compatible-2026-07-14/chat_template.jinja' \
    '--image-max-tokens 1120' '--offline' '--no-ui' '-t 6' '-tb 6'; do
    [[ "$command" == *" $required "* ]] || die "effective Genius command is missing exact $required"
  done
  [[ "$command" != *'--swa-full'* ]] || die "effective Genius command enables forbidden --swa-full"
  command=" $(docker inspect llm-embed --format '{{join .Config.Cmd " "}}') "
  for required in '/models/retrieval/2026-07-16/bge-m3-FP16.gguf' '--alias bge-m3' '--embedding' '--pooling cls' '--offline' '--no-ui'; do
    [[ "$command" == *" $required "* ]] || die "effective embedding command is missing $required"
  done
  command=" $(docker inspect llm-rerank --format '{{join .Config.Cmd " "}}') "
  for required in '/models/retrieval/2026-07-16/bge-reranker-v2-m3-FP16.gguf' '--alias bge-reranker-v2-m3' '--rerank' '--offline' '--no-ui'; do
    [[ "$command" == *" $required "* ]] || die "effective reranker command is missing $required"
  done
}

verify_product_models() {
  [[ -f "$LLM_STACK_DIR/docker-compose.yml" ]] || die "missing LLM stack compose"
  [[ -x "$REGISTRY_VERIFY" ]] || die "missing executable model registry verifier"
  [[ -x "$RUNTIME_ATTEST" ]] || die "missing executable model runtime attester"
  # The cold 12B/E4B/E2B catalogue is verified separately with `all`; runtime
  # verification re-attests only the artifacts this production topology opens.
  "$REGISTRY_VERIFY" runtime
  wait_health "http://127.0.0.1:${CHAT_PORT}/health" "$GENIUS_CONTAINER" || die "$GENIUS_CONTAINER failed health on :$CHAT_PORT"
  wait_health "http://127.0.0.1:8220/health" "llm-embed" || die "llm-embed failed health on :8220"
  wait_health "http://127.0.0.1:8221/health" "llm-rerank" || die "llm-rerank failed health on :8221"
  verify_runtime_containers
  # Re-hash after the containers have opened their read-only mounts. /mnt/d is
  # DrvFS and reports broad mode bits, so pre/post byte attestation is the
  # enforceable WS integrity boundary.
  "$REGISTRY_VERIFY" runtime
  # Product proxies receive only the signed statement and Ed25519 public key.
  # The private signer remains under /home/dev/.shinrai outside every edition.
  "$RUNTIME_ATTEST"
}

start_product_models() {
  [[ -f "$LLM_STACK_DIR/docker-compose.yml" ]] || die "missing LLM stack compose"
  [[ -f "$LLM_ENV_FILE" ]] || die "missing protected LLM environment: $LLM_ENV_FILE"
  [[ -x "$REGISTRY_VERIFY" ]] || die "missing executable model registry verifier"
  [[ -x "$RUNTIME_ATTEST" ]] || die "missing executable model runtime attester"
  "$REGISTRY_VERIFY" runtime
  local compose=(docker compose -f "$LLM_STACK_DIR/docker-compose.yml" --env-file "$LLM_ENV_FILE")
  log "starting attested Shinrai Models on :$CHAT_PORT, :8220 and :8221"
  "${compose[@]}" up -d --force-recreate llm-genius embed rerank
  verify_product_models
  mkdir -p "$(dirname "$ACTIVE_FILE")"
  printf 'product\n' >"$ACTIVE_FILE"
}

start_retrieval_models() {
  [[ -f "$LLM_ENV_FILE" ]] || die "missing protected LLM environment: $LLM_ENV_FILE"
  local compose=(docker compose -f "$LLM_STACK_DIR/docker-compose.yml" --env-file "$LLM_ENV_FILE")
  log "starting the pinned retrieval plane after exclusive Genius reconciliation"
  "${compose[@]}" up -d --force-recreate embed rerank
}

show_status() {
  printf 'active (required): product\n'
  printf 'chat endpoint:    http://127.0.0.1:%s/v1\n' "$CHAT_PORT"
  docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}' |
    grep -E "NAMES|${GENIUS_CONTAINER}|llm-embed|llm-rerank" || true
  nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader 2>/dev/null || true
}

list_models() {
  cat <<'EOF'
registered product models:
  shinrai-genius  Shinrai Models local multimodal reasoning endpoint (:8003)
  shinrai-ovis-ocr Shinrai Models document extraction endpoint (:9011)

Third-party weight provenance is recorded in the model registry and licenses.
Alternative chat-model switch modes are intentionally unsupported.
EOF
}

case "${1:-status}" in
  product|genius|shinrai-genius)
    if [[ "${SHINRAI_ALLOW_LEGACY_MULTI_MODEL_SWITCH:-0}" == "1" ]]; then
      start_product_models
    else
      "$EXCLUSIVE_ROUTER" activate 26b-a4b
      start_retrieval_models
      verify_product_models
      mkdir -p "$(dirname "$ACTIVE_FILE")"
      printf 'product\n' >"$ACTIVE_FILE"
    fi
    show_status
    ;;
  verify)
    log "verifying the already-running Shinrai Models plane without recreating it"
    [[ "${SHINRAI_ALLOW_LEGACY_MULTI_MODEL_SWITCH:-0}" == "1" ]] || "$EXCLUSIVE_ROUTER" status
    verify_product_models
    show_status
    ;;
  status)
    [[ "${SHINRAI_ALLOW_LEGACY_MULTI_MODEL_SWITCH:-0}" == "1" ]] || "$EXCLUSIVE_ROUTER" status
    show_status
    ;;
  list)
    [[ "${SHINRAI_ALLOW_LEGACY_MULTI_MODEL_SWITCH:-0}" == "1" ]] || "$EXCLUSIVE_ROUTER" list
    list_models
    ;;
  *) die "usage: $0 {product|genius|verify|status|list}" ;;
esac
