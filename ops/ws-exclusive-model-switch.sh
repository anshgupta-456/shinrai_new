#!/usr/bin/env bash
# ws-exclusive-model-switch.sh — one GPU-resident generative model for the WS.
#
# This is the host-side arbitration boundary for client demonstrations. It never
# accepts an arbitrary image, command, or filesystem path: profiles are a small
# allow-list rooted in the attested model registry. A switch serializes through
# flock, gracefully stops only named GPU model containers, starts one llama.cpp
# slot on the canonical :8003 endpoint, proves health/model identity, then writes
# an atomic state document for products and other agents to read.
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
REGISTRY="${SHINRAI_MODEL_REGISTRY:-$REPO/deploy/llm-stack/model-registry.json}"
MODEL_ROOT="${SHINRAI_MODEL_ROOT:-/mnt/d/models}"
STATE_FILE="${SHINRAI_ACTIVE_GPU_MODEL:-/home/dev/.shinrai/active-gpu-model.json}"
LOCK_FILE="${SHINRAI_GPU_MODEL_LOCK:-/home/dev/.shinrai/active-gpu-model.lock}"
SLOT_CONTAINER="${SHINRAI_GPU_SLOT_CONTAINER:-llm-genius}"
SLOT_NETWORK="${SHINRAI_GPU_SLOT_NETWORK:-llm-stack-net}"
SLOT_PORT="${SHINRAI_GPU_SLOT_PORT:-8003}"
DRAIN_SECONDS="${SHINRAI_GPU_MODEL_DRAIN_SECONDS:-30}"
HEALTH_ATTEMPTS="${SHINRAI_GPU_MODEL_HEALTH_ATTEMPTS:-120}"
SLOT_ENGINE="${SHINRAI_GPU_SLOT_ENGINE:-llama.cpp}"

# Only these containers are controller-owned GPU model processes. The list is
# deliberately explicit: product/API/DB containers are never stopped here.
MANAGED_GPU_CONTAINERS="${SHINRAI_MANAGED_GPU_CONTAINERS:-
llm-genius llm-qwopus llm-embed llm-rerank
shinrai-exclusive-llm
shinrai-factory-llm shinrai-factory-embed shinrai-factory-rerank
shinrai-ovis-ocr ingest-ocr-server-1 shinrai-asr}"

log() { printf '[exclusive-model-switch] %s\n' "$*"; }
die() { printf '[exclusive-model-switch] ERROR: %s\n' "$*" >&2; exit 1; }

require_command() { command -v "$1" >/dev/null 2>&1 || die "$1 is required"; }

for command in docker jq curl sha256sum stat flock; do require_command "$command"; done
[[ -f "$REGISTRY" && ! -L "$REGISTRY" ]] || die "missing regular registry: $REGISTRY"
[[ -d "$MODEL_ROOT" && ! -L "$MODEL_ROOT" ]] || die "missing regular model root: $MODEL_ROOT"
mkdir -p "$(dirname "$STATE_FILE")" "$(dirname "$LOCK_FILE")"
exec 9>"$LOCK_FILE"
flock -x 9

profile_query() {
  case "$1" in
    26b-a4b|shinrai-genius) printf '%s' '.production' ;;
    12b|shinrai-gemma-4-12b) printf '%s' '.evaluation_only["12b"]' ;;
    e4b|shinrai-gemma-4-e4b) printf '%s' '.evaluation_only["e4b"]' ;;
    e2b|shinrai-gemma-4-e2b) printf '%s' '.evaluation_only["e2b"]' ;;
    *) die "unknown profile: $1 (use: list)" ;;
  esac
}

profile_alias() {
  case "$1" in
    26b-a4b|shinrai-genius) printf '%s' 'shinrai-genius' ;;
    12b|shinrai-gemma-4-12b) printf '%s' 'shinrai-gemma-4-12b' ;;
    e4b|shinrai-gemma-4-e4b) printf '%s' 'shinrai-gemma-4-e4b' ;;
    e2b|shinrai-gemma-4-e2b) printf '%s' 'shinrai-gemma-4-e2b' ;;
    *) die "unknown profile: $1" ;;
  esac
}

canonical_profile() {
  case "$1" in
    26b-a4b|shinrai-genius) printf '%s' '26b-a4b' ;;
    12b|shinrai-gemma-4-12b) printf '%s' '12b' ;;
    e4b|shinrai-gemma-4-e4b) printf '%s' 'e4b' ;;
    e2b|shinrai-gemma-4-e2b) printf '%s' 'e2b' ;;
    *) die "unknown profile: $1" ;;
  esac
}

safe_relative_path() {
  local path="$1"
  [[ -n "$path" && "$path" != /* && "$path" != *'..'* ]] || die "unsafe model path"
}

verify_artifact() {
  local query="$1" label="$2" relative size sha path actual_size actual_sha
  relative="$(jq -er "$query.path" "$REGISTRY")"
  size="$(jq -er "$query.size" "$REGISTRY")"
  sha="$(jq -er "$query.sha256" "$REGISTRY")"
  safe_relative_path "$relative"
  path="$MODEL_ROOT/$relative"
  [[ -f "$path" && ! -L "$path" ]] || die "$label is missing or not a regular file: $path"
  actual_size="$(stat -c %s "$path")"
  [[ "$actual_size" == "$size" ]] || die "$label size mismatch: $actual_size != $size"
  actual_sha="$(sha256sum "$path" | cut -d ' ' -f 1)"
  [[ "$actual_sha" == "$sha" ]] || die "$label SHA-256 mismatch"
  printf '%s' "$relative"
}

stop_if_running() {
  local container="$1" image
  [[ "$container" == "$SLOT_CONTAINER" ]] && return 0
  if [[ "$(docker inspect --format '{{.State.Running}}' "$container" 2>/dev/null || true)" == "true" ]]; then
    case "$container" in
      shinrai-factory-llm|shinrai-factory-embed|shinrai-factory-rerank)
        image="$(docker inspect --format '{{.Config.Image}}' "$container" 2>/dev/null || true)"
        if [[ "$image" == "caddy:2-alpine" ]]; then
          log "preserving Factory umbrella model bridge: $container"
          return 0
        fi
        ;;
    esac
    log "draining managed GPU model container: $container"
    docker stop --time "$DRAIN_SECONDS" "$container" >/dev/null
  fi
}

stop_managed_models() {
  local container
  for container in $MANAGED_GPU_CONTAINERS; do stop_if_running "$container"; done
  if [[ "$(docker inspect --format '{{.State.Running}}' "$SLOT_CONTAINER" 2>/dev/null || true)" == "true" ]]; then
    log "draining prior exclusive GPU slot: $SLOT_CONTAINER"
    docker stop --time "$DRAIN_SECONDS" "$SLOT_CONTAINER" >/dev/null
  fi
  docker rm "$SLOT_CONTAINER" >/dev/null 2>&1 || true
}

wait_for_slot() {
  local alias="$1" models
  for _ in $(seq 1 "$HEALTH_ATTEMPTS"); do
    if [[ "$(docker inspect --format '{{.State.Running}}' "$SLOT_CONTAINER" 2>/dev/null || true)" != "true" ]]; then
      return 1
    fi
    if curl -fsS "http://127.0.0.1:${SLOT_PORT}/health" >/dev/null 2>&1; then
      models="$(curl -fsS "http://127.0.0.1:${SLOT_PORT}/v1/models" 2>/dev/null || true)"
      if jq -e --arg alias "$alias" '.data[]? | select(.id == $alias)' <<<"$models" >/dev/null 2>&1; then
        return 0
      fi
    fi
    sleep 2
  done
  return 1
}

state_is_ready() {
  local profile="$1" alias="$2" state models
  [[ -f "$STATE_FILE" && ! -L "$STATE_FILE" ]] || return 1
  state="$(cat "$STATE_FILE")"
  jq -e --arg profile "$profile" --arg alias "$alias" \
    '.state == "ready" and .profile == $profile and .alias == $alias' <<<"$state" >/dev/null 2>&1 || return 1
  curl -fsS "http://127.0.0.1:${SLOT_PORT}/health" >/dev/null 2>&1 || return 1
  models="$(curl -fsS "http://127.0.0.1:${SLOT_PORT}/v1/models" 2>/dev/null || true)"
  jq -e --arg alias "$alias" '.data[]? | select(.id == $alias)' <<<"$models" >/dev/null 2>&1
}

write_state() {
  local state="$1" profile="${2:-}" alias="${3:-}" weights="${4:-}" projector="${5:-}" template="${6:-}" image="${7:-}" tmp
  tmp="$(mktemp "$(dirname "$STATE_FILE")/.active-gpu-model.XXXXXX")"
  jq -n \
    --arg state "$state" \
    --arg profile "$profile" \
    --arg alias "$alias" \
    --arg weights "$weights" \
    --arg projector "$projector" \
    --arg chat_template "$template" \
    --arg image "$image" \
    --arg endpoint "http://127.0.0.1:${SLOT_PORT}/v1" \
    --arg updated_at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    --arg engine "$SLOT_ENGINE" \
    '{state:$state, profile:$profile, alias:$alias, engine:$engine, endpoint:$endpoint, weights:$weights, projector:$projector, chat_template:$chat_template, image:$image, updated_at:$updated_at}' >"$tmp"
  chmod 0600 "$tmp"
  mv -f "$tmp" "$STATE_FILE"
}

ACTIVATING=0
ACTIVE_PROFILE=""
ACTIVE_ALIAS=""
ACTIVE_WEIGHTS=""
ACTIVE_PROJECTOR=""
ACTIVE_TEMPLATE=""
ACTIVE_IMAGE=""

cleanup_interrupted_activation() {
  local exit_status=$?
  if [[ "$ACTIVATING" == "1" ]]; then
    log "activation interrupted; removing incomplete exclusive GPU slot"
    docker rm -f "$SLOT_CONTAINER" >/dev/null 2>&1 || true
    write_state "failed" "$ACTIVE_PROFILE" "$ACTIVE_ALIAS" "$ACTIVE_WEIGHTS" "$ACTIVE_PROJECTOR" "$ACTIVE_TEMPLATE" "$ACTIVE_IMAGE" || true
  fi
  exit "$exit_status"
}

trap cleanup_interrupted_activation INT TERM HUP

activate() {
  local profile alias expected_alias query runtime_query weights projector template image image_id actual_image_id
  local context parallel cache_k cache_v image_tokens reasoning_budget lifecycle admission
  local -a template_args=()
  profile="$(canonical_profile "$1")"
  query="$(profile_query "$profile")"
  expected_alias="$(profile_alias "$profile")"
  alias="$(jq -er "$query.alias" "$REGISTRY")"
  [[ "$alias" == "$expected_alias" ]] || die "$profile registry alias is invalid"
  if [[ "$profile" != "26b-a4b" ]]; then
    lifecycle="$(jq -er "$query.lifecycle" "$REGISTRY")"
    admission="$(jq -er "$query.admission" "$REGISTRY")"
    [[ "$lifecycle" == "evaluation-only" ]] || die "$profile is outside the evaluation-only boundary"
    jq -e "$query.activation_enabled == true" "$REGISTRY" >/dev/null \
      || die "$profile remains quarantined ($admission)"
  fi
  runtime_query="$query.runtime"
  # Activation is deliberately a fresh, serialized reconciliation. A healthy
  # alias and an old state file are not proof that the container still uses
  # the registry's current paths, template, context, KV cache, or image ID.
  # `status` is the non-mutating operation; `activate` always re-attests bytes
  # before replacing the one managed slot.
  weights="$(verify_artifact "$query.weights" "$profile weights")"
  projector="$(verify_artifact "$query.projector" "$profile projector")"
  template=""
  if [[ "$profile" == "26b-a4b" ]]; then
    [[ "$(jq -er '.production.runtime.chat_template_source' "$REGISTRY")" == "pinned_file" ]] \
      || die "26B production must use a pinned chat-template file"
    template="$(verify_artifact '.production.chat_template' "$profile chat template")"
    template_args=(--chat-template-file "/models/$template")
  fi
  image="${SHINRAI_GPU_SLOT_IMAGE:-$(jq -er '.serving_runtime.image' "$REGISTRY")}"
  image_id="$(jq -r '.serving_runtime.image_id // empty' "$REGISTRY")"
  if [[ "$image" != *@sha256:* ]]; then
    [[ "$image_id" == sha256:* ]] || die "a local serving image requires an expected immutable image_id"
    actual_image_id="$(docker image inspect --format '{{.Id}}' "$image" 2>/dev/null || true)"
    [[ "$actual_image_id" == "$image_id" ]] || die "local serving image ID does not match its registry attestation"
  fi
  context="$(jq -er "$runtime_query.context_size" "$REGISTRY")"
  parallel="$(jq -er "$runtime_query.parallel" "$REGISTRY")"
  cache_k="$(jq -er "$runtime_query.cache_type_k" "$REGISTRY")"
  cache_v="$(jq -er "$runtime_query.cache_type_v" "$REGISTRY")"
  image_tokens="$(jq -er "$runtime_query.image_max_tokens" "$REGISTRY")"
  reasoning_budget="$(jq -er "$runtime_query.reasoning_budget" "$REGISTRY")"

  ACTIVE_PROFILE="$profile"
  ACTIVE_ALIAS="$alias"
  ACTIVE_WEIGHTS="$weights"
  ACTIVE_PROJECTOR="$projector"
  ACTIVE_TEMPLATE="$template"
  ACTIVE_IMAGE="$image"
  ACTIVATING=1
  log "switching exclusive GPU slot to $profile ($alias)"
  write_state "activating" "$profile" "$alias" "$weights" "$projector" "$template" "$image"
  stop_managed_models
  docker network inspect "$SLOT_NETWORK" >/dev/null 2>&1 || docker network create "$SLOT_NETWORK" >/dev/null
  if ! docker run -d \
    --name "$SLOT_CONTAINER" \
    --restart unless-stopped \
    --gpus all \
    --network "$SLOT_NETWORK" \
    --network-alias llm-genius \
    --label 'shinrai.gpu-model=managed' \
    --label "shinrai.gpu-profile=$profile" \
    --health-cmd 'curl -sf http://127.0.0.1:8080/health || exit 1' \
    --health-interval 10s \
    --health-timeout 5s \
    --health-retries 10 \
    --health-start-period 30s \
    -p "127.0.0.1:${SLOT_PORT}:8080" \
    -v "$MODEL_ROOT:/models:ro" \
    "$image" \
    -m "/models/$weights" \
    --mmproj "/models/$projector" \
    --alias "$alias" \
    -ngl 999 -fa on -c "$context" -np "$parallel" --cont-batching --kv-unified \
    -ctk "$cache_k" -ctv "$cache_v" \
    -b 2048 -ub 2048 --cache-reuse 256 --reasoning-budget "$reasoning_budget" \
    --temp 1.0 --top-p 0.95 --top-k 64 \
    --jinja ${template_args[@]+"${template_args[@]}"} --image-max-tokens "$image_tokens" --offline --no-ui \
    --metrics --slots -t 6 -tb 6 --host 0.0.0.0 --port 8080 >/dev/null; then
    write_state "failed" "$profile" "$alias" "$weights" "$projector" "$template" "$image"
    ACTIVATING=0
    die "Docker could not start the exclusive slot"
  fi
  if ! wait_for_slot "$alias"; then
    docker logs --tail 80 "$SLOT_CONTAINER" >&2 || true
    docker rm -f "$SLOT_CONTAINER" >/dev/null 2>&1 || true
    write_state "failed" "$profile" "$alias" "$weights" "$projector" "$template" "$image"
    ACTIVATING=0
    die "$profile did not prove health and model identity"
  fi
  write_state "ready" "$profile" "$alias" "$weights" "$projector" "$template" "$image"
  ACTIVATING=0
  log "$profile is ready; all declared GPU model peers are stopped"
  cat "$STATE_FILE"
}

list_profiles() {
  jq --arg engine "$SLOT_ENGINE" '{
    endpoint:"http://127.0.0.1:8003/v1",
    engine:$engine,
    profiles:[
      {profile:"26b-a4b", alias:.production.alias, production:true, activation_enabled:true, admission:"production"},
      {profile:"12b", alias:.evaluation_only["12b"].alias, production:false, activation_enabled:.evaluation_only["12b"].activation_enabled, admission:.evaluation_only["12b"].admission, artifact_status:.evaluation_only["12b"].artifact_status},
      {profile:"e4b", alias:.evaluation_only.e4b.alias, production:false, activation_enabled:.evaluation_only.e4b.activation_enabled, admission:.evaluation_only.e4b.admission, artifact_status:.evaluation_only.e4b.artifact_status},
      {profile:"e2b", alias:.evaluation_only.e2b.alias, production:false, activation_enabled:.evaluation_only.e2b.activation_enabled, admission:.evaluation_only.e2b.admission, artifact_status:.evaluation_only.e2b.artifact_status}
    ]
  }' "$REGISTRY"
}

status() {
  if [[ -f "$STATE_FILE" && ! -L "$STATE_FILE" ]]; then
    cat "$STATE_FILE"
  else
    jq -n '{state:"idle", endpoint:"http://127.0.0.1:8003/v1"}'
  fi
  docker ps --filter 'label=shinrai.gpu-model=managed' --format '{{.Names}} {{.Status}}' || true
}

stop_all() {
  log "stopping all declared GPU model containers"
  stop_managed_models
  rm -f "$STATE_FILE"
  status
}

case "${1:-status}" in
  activate) [[ $# -eq 2 ]] || die "usage: $0 activate {26b-a4b|12b|e4b|e2b}"; activate "$2" ;;
  status) [[ $# -eq 1 ]] || die "usage: $0 status"; status ;;
  stop) [[ $# -eq 1 ]] || die "usage: $0 stop"; stop_all ;;
  list) [[ $# -eq 1 ]] || die "usage: $0 list"; list_profiles ;;
  *) die "usage: $0 {activate <profile>|status|stop|list}" ;;
esac
