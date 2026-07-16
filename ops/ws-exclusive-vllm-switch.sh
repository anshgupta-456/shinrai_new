#!/usr/bin/env bash
# ws-exclusive-vllm-switch.sh — the vLLM/TurboQuant exclusive GPU authority.
#
# Profiles are explicit, digest-pinned, and require a locally attested native
# Hugging Face model directory. One selected model gets the whole GPU; this
# script stops only named model containers, never product/control-plane services.
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
REGISTRY="${SHINRAI_VLLM_MODEL_REGISTRY:-$REPO/deploy/exclusive-gpu-models/vllm-model-registry.json}"
MODEL_ROOT="${SHINRAI_MODEL_ROOT:-/mnt/d/models}"
STATE_FILE="${SHINRAI_ACTIVE_GPU_MODEL:-/home/dev/.shinrai/active-gpu-model.json}"
LOCK_FILE="${SHINRAI_GPU_MODEL_LOCK:-/home/dev/.shinrai/active-gpu-model.lock}"
SLOT_CONTAINER="${SHINRAI_GPU_SLOT_CONTAINER:-shinrai-exclusive-vllm}"
LEGACY_SLOT_CONTAINER="${SHINRAI_LEGACY_GPU_SLOT_CONTAINER:-shinrai-exclusive-llm}"
SLOT_NETWORK="${SHINRAI_GPU_SLOT_NETWORK:-llm-stack-net}"
SLOT_PORT="${SHINRAI_GPU_SLOT_PORT:-8003}"
DRAIN_SECONDS="${SHINRAI_GPU_MODEL_DRAIN_SECONDS:-30}"
HEALTH_ATTEMPTS="${SHINRAI_GPU_MODEL_HEALTH_ATTEMPTS:-180}"

MANAGED_GPU_CONTAINERS="${SHINRAI_MANAGED_GPU_CONTAINERS:-
llm-genius llm-qwopus llm-embed llm-rerank
shinrai-factory-llm shinrai-factory-embed shinrai-factory-rerank
shinrai-ovis-ocr ingest-ocr-server-1 shinrai-asr}"

log() { printf '[exclusive-vllm-switch] %s\n' "$*"; }
die() { printf '[exclusive-vllm-switch] ERROR: %s\n' "$*" >&2; exit 1; }
require_command() { command -v "$1" >/dev/null 2>&1 || die "$1 is required"; }
safe_relative_path() { [[ -n "$1" && "$1" != /* && "$1" != *'..'* ]] || die "unsafe model path"; }

for command in docker jq curl flock; do require_command "$command"; done
[[ -f "$REGISTRY" && ! -L "$REGISTRY" ]] || die "missing regular registry: $REGISTRY"
[[ -d "$MODEL_ROOT" && ! -L "$MODEL_ROOT" ]] || die "missing regular model root: $MODEL_ROOT"
mkdir -p "$(dirname "$STATE_FILE")" "$(dirname "$LOCK_FILE")"
exec 9>"$LOCK_FILE"
flock -x 9

profile_query() {
  case "$1" in
    e2b|shinrai-gemma-4-e2b) printf '%s' '.profiles.e2b' ;;
    e4b|shinrai-gemma-4-e4b) printf '%s' '.profiles.e4b' ;;
    12b|shinrai-gemma-4-12b) printf '%s' '.profiles["12b"]' ;;
    26b-a4b|shinrai-genius) die "26b-a4b is unsupported by the native vLLM lane; see registry reason" ;;
    *) die "unknown profile: $1 (use: list)" ;;
  esac
}

canonical_profile() {
  case "$1" in
    e2b|shinrai-gemma-4-e2b) printf '%s' e2b ;;
    e4b|shinrai-gemma-4-e4b) printf '%s' e4b ;;
    12b|shinrai-gemma-4-12b) printf '%s' 12b ;;
    *) die "unknown profile: $1" ;;
  esac
}

stop_if_running() {
  local container="$1"
  if [[ "$(docker inspect --format '{{.State.Running}}' "$container" 2>/dev/null || true)" == "true" ]]; then
    log "draining managed GPU model container: $container"
    docker stop --time "$DRAIN_SECONDS" "$container" >/dev/null
  fi
}

remove_slot() {
  local container="$1"
  stop_if_running "$container"
  docker rm "$container" >/dev/null 2>&1 || true
}

stop_managed_models() {
  local container
  for container in $MANAGED_GPU_CONTAINERS; do stop_if_running "$container"; done
  remove_slot "$LEGACY_SLOT_CONTAINER"
  remove_slot "$SLOT_CONTAINER"
}

verify_model_directory() {
  local query="$1" relative path model_id revision artifact disabled_reason
  if ! jq -e "$query.enabled == true" "$REGISTRY" >/dev/null; then
    disabled_reason="$(jq -r "$query.disabled_reason // \"not qualified\"" "$REGISTRY")"
    die "$(jq -r "$query.alias" "$REGISTRY") is disabled: $disabled_reason"
  fi
  relative="$(jq -er "$query.path" "$REGISTRY")"
  model_id="$(jq -er "$query.model_id" "$REGISTRY")"
  revision="$(jq -er "$query.revision" "$REGISTRY")"
  safe_relative_path "$relative"
  path="$MODEL_ROOT/$relative"
  [[ -d "$path" && ! -L "$path" ]] || die "model directory is missing or symlinked: $path"
  [[ -f "$path/config.json" && -f "$path/model.safetensors" ]] || die "model directory is incomplete: $path"
  artifact="$path/.shinrai-artifact.json"
  [[ -f "$artifact" && ! -L "$artifact" ]] || die "model has no completed-download attestation: $artifact"
  jq -e --arg model_id "$model_id" --arg revision "$revision" \
    '.model_id == $model_id and .revision == $revision and .state == "verified"' "$artifact" >/dev/null \
    || die "model attestation does not match the pinned Hub revision"
  printf '%s' "$relative"
}

write_state() {
  local state="$1" profile="${2:-}" alias="${3:-}" model_id="${4:-}" revision="${5:-}" image="${6:-}" tmp
  tmp="$(mktemp "$(dirname "$STATE_FILE")/.active-gpu-model.XXXXXX")"
  jq -n \
    --arg state "$state" --arg profile "$profile" --arg alias "$alias" \
    --arg model_id "$model_id" --arg revision "$revision" --arg image "$image" \
    --arg endpoint "http://127.0.0.1:${SLOT_PORT}/v1" \
    --arg updated_at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    '{state:$state,profile:$profile,alias:$alias,engine:"vllm",model_id:$model_id,revision:$revision,image:$image,endpoint:$endpoint,updated_at:$updated_at}' >"$tmp"
  chmod 0600 "$tmp"
  mv -f "$tmp" "$STATE_FILE"
}

wait_for_slot() {
  local alias="$1" models
  for _ in $(seq 1 "$HEALTH_ATTEMPTS"); do
    [[ "$(docker inspect --format '{{.State.Running}}' "$SLOT_CONTAINER" 2>/dev/null || true)" == "true" ]] || return 1
    if curl -fsS "http://127.0.0.1:${SLOT_PORT}/health" >/dev/null 2>&1; then
      models="$(curl -fsS "http://127.0.0.1:${SLOT_PORT}/v1/models" 2>/dev/null || true)"
      if jq -e --arg alias "$alias" '.data[]? | select(.id == $alias)' <<<"$models" >/dev/null 2>&1; then return 0; fi
    fi
    sleep 2
  done
  return 1
}

activate() {
  local profile query alias model_id revision relative image image_id actual_image_id context memory kv_dtype container_port
  profile="$(canonical_profile "$1")"
  query="$(profile_query "$profile")"
  alias="$(jq -er "$query.alias" "$REGISTRY")"
  model_id="$(jq -er "$query.model_id" "$REGISTRY")"
  revision="$(jq -er "$query.revision" "$REGISTRY")"
  relative="$(verify_model_directory "$query")"
  image="$(jq -er '.runtime.image' "$REGISTRY")"
  image_id="$(jq -r '.runtime.image_id // empty' "$REGISTRY")"
  context="$(jq -er "$query.max_model_len" "$REGISTRY")"
  memory="$(jq -er "$query.gpu_memory_utilization" "$REGISTRY")"
  kv_dtype="$(jq -er '.runtime.kv_cache_dtype' "$REGISTRY")"
  container_port="$(jq -er '.runtime.container_port' "$REGISTRY")"
  docker image inspect "$image" >/dev/null 2>&1 || die "pinned vLLM image is not present; pull it before activation"
  if [[ "$image" == *@sha256:* ]]; then
    :
  else
    [[ "$image_id" == sha256:* ]] || die "local vLLM image needs an expected immutable image_id"
    actual_image_id="$(docker image inspect --format '{{.Id}}' "$image")"
    [[ "$actual_image_id" == "$image_id" ]] || die "local vLLM image ID does not match its registry attestation"
  fi

  log "switching exclusive GPU slot to $profile ($alias)"
  write_state activating "$profile" "$alias" "$model_id" "$revision" "$image"
  stop_managed_models
  docker network inspect "$SLOT_NETWORK" >/dev/null 2>&1 || docker network create "$SLOT_NETWORK" >/dev/null
  if ! docker run -d --name "$SLOT_CONTAINER" --gpus all --ipc host --shm-size 16g \
    -e VLLM_WSL2_ENABLE_PIN_MEMORY=1 \
    --network "$SLOT_NETWORK" --network-alias llm-genius \
    --label shinrai.gpu-model=managed --label "shinrai.gpu-profile=$profile" \
    -p "127.0.0.1:${SLOT_PORT}:${container_port}" -v "$MODEL_ROOT:/models:ro" \
    "$image" --model "/models/$relative" --served-model-name "$alias" \
    --host 0.0.0.0 --port "$container_port" --tensor-parallel-size 1 \
    --max-model-len "$context" --gpu-memory-utilization "$memory" \
    --kv-cache-dtype "$kv_dtype" >/dev/null; then
    write_state failed "$profile" "$alias" "$model_id" "$revision" "$image"
    die "Docker could not start the vLLM exclusive slot"
  fi
  if ! wait_for_slot "$alias"; then
    docker logs --tail 120 "$SLOT_CONTAINER" >&2 || true
    docker rm -f "$SLOT_CONTAINER" >/dev/null 2>&1 || true
    write_state failed "$profile" "$alias" "$model_id" "$revision" "$image"
    die "$profile did not prove vLLM health and model identity"
  fi
  write_state ready "$profile" "$alias" "$model_id" "$revision" "$image"
  log "$profile is ready; all declared GPU model peers are stopped"
  cat "$STATE_FILE"
}

list_profiles() {
  jq '{engine:.runtime.engine,version:.runtime.version,endpoint:"http://127.0.0.1:8003/v1",profiles:(.profiles | to_entries | map({profile:.key,alias:.value.alias,model_id:.value.model_id,revision:.value.revision,enabled:.value.enabled,disabled_reason:.value.disabled_reason})),unsupported_profiles:.unsupported_profiles}' "$REGISTRY"
}

status() {
  [[ -f "$STATE_FILE" && ! -L "$STATE_FILE" ]] && cat "$STATE_FILE" || jq -n '{state:"idle",endpoint:"http://127.0.0.1:8003/v1"}'
  docker ps --filter label=shinrai.gpu-model=managed --format '{{.Names}} {{.Status}}' || true
}

stop_all() { log "stopping all declared GPU model containers"; stop_managed_models; rm -f "$STATE_FILE"; status; }

case "${1:-status}" in
  activate) [[ $# -eq 2 ]] || die "usage: $0 activate {e2b|e4b|12b}"; activate "$2" ;;
  status) [[ $# -eq 1 ]] || die "usage: $0 status"; status ;;
  stop) [[ $# -eq 1 ]] || die "usage: $0 stop"; stop_all ;;
  list) [[ $# -eq 1 ]] || die "usage: $0 list"; list_profiles ;;
  *) die "usage: $0 {activate <profile>|status|stop|list}" ;;
esac
