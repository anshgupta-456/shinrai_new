#!/usr/bin/env bash
# Run one sealed llama.cpp concurrency profile, then restore the canonical
# production model plane even when startup or load generation fails.
set -euo pipefail

SOURCE_ROOT="${SHINRAI_BENCHMARK_SOURCE_ROOT:-/home/dev/projects/shinrai-ws}"
LIVE_ROOT="${SHINRAI_LIVE_ROOT:-/home/dev/projects/shinrai-ws}"
MODEL_ROOT="${SHINRAI_MODEL_ROOT:-/mnt/d/models}"
OUTPUT_ROOT="${2:-}"
PROFILE="${1:-}"
BENCHMARK_CONTAINER="shinrai-inference-benchmark-llamacpp"
MODEL_PORT="8003"
LOCK_FILE="${SHINRAI_BENCHMARK_LOCK:-/home/dev/.shinrai/inference-benchmark.lock}"
REGISTRY="$SOURCE_ROOT/deploy/llm-stack/model-registry.json"
HARNESS="$SOURCE_ROOT/ops/ws-inference-concurrency-benchmark.mjs"
RESTORE="$LIVE_ROOT/ops/ws-llm-switch.sh"
MODEL_STOPPED=0

log() { printf '[llamacpp-concurrency-profile] %s\n' "$*"; }
die() { printf '[llamacpp-concurrency-profile] ERROR: %s\n' "$*" >&2; exit 1; }
require_command() { command -v "$1" >/dev/null 2>&1 || die "$1 is required"; }

for command in curl docker flock jq node nvidia-smi; do require_command "$command"; done
[[ "$SOURCE_ROOT" == /* && -d "$SOURCE_ROOT" && ! -L "$SOURCE_ROOT" ]] || die "source root must be an absolute regular directory"
[[ "$LIVE_ROOT" == /* && -d "$LIVE_ROOT" && ! -L "$LIVE_ROOT" ]] || die "live root must be an absolute regular directory"
[[ "$MODEL_ROOT" == /* && -d "$MODEL_ROOT" && ! -L "$MODEL_ROOT" ]] || die "model root must be an absolute regular directory"
[[ -f "$REGISTRY" && ! -L "$REGISTRY" ]] || die "missing regular model registry"
[[ -f "$HARNESS" && ! -L "$HARNESS" ]] || die "missing regular benchmark harness"
[[ -x "$RESTORE" && ! -L "$RESTORE" ]] || die "missing executable canonical restore controller"
[[ -n "$OUTPUT_ROOT" && "$OUTPUT_ROOT" == /* ]] || die "usage: $0 {np20-32k|np20-64k} /absolute/output/root"
[[ ! -e "$OUTPUT_ROOT" ]] || die "output root already exists: $OUTPUT_ROOT"

case "$PROFILE" in
  np20-32k) CONTEXT_SIZE=32768 ;;
  np20-64k) CONTEXT_SIZE=65536 ;;
  *) die "usage: $0 {np20-32k|np20-64k} /absolute/output/root" ;;
esac

umask 077
install -d -m 0700 "$(dirname "$LOCK_FILE")" "$OUTPUT_ROOT"
exec 9>"$LOCK_FILE"
flock -n 9 || die "another inference benchmark is active"

IMAGE="$(jq -er '.serving_runtime.image' "$REGISTRY")"
EXPECTED_IMAGE_ID="$(jq -er '.serving_runtime.image_id' "$REGISTRY")"
ACTUAL_IMAGE_ID="$(docker image inspect --format '{{.Id}}' "$IMAGE" 2>/dev/null || true)"
[[ "$ACTUAL_IMAGE_ID" == "$EXPECTED_IMAGE_ID" ]] || die "llama.cpp image does not match the registry attestation"

ALIAS="$(jq -er '.production.alias' "$REGISTRY")"
WEIGHTS="$(jq -er '.production.weights.path' "$REGISTRY")"
PROJECTOR="$(jq -er '.production.projector.path' "$REGISTRY")"
TEMPLATE="$(jq -er '.production.chat_template.path' "$REGISTRY")"
for relative in "$WEIGHTS" "$PROJECTOR" "$TEMPLATE"; do
  [[ "$relative" != /* && "$relative" != *'..'* && -f "$MODEL_ROOT/$relative" ]] \
    || die "unsafe or missing model artifact: $relative"
done

restore_product() {
  local exit_status=$?
  trap - EXIT INT TERM HUP
  docker logs "$BENCHMARK_CONTAINER" >"$OUTPUT_ROOT/server.log" 2>&1 || true
  docker inspect "$BENCHMARK_CONTAINER" >"$OUTPUT_ROOT/container-inspect.json" 2>/dev/null || true
  docker rm -f "$BENCHMARK_CONTAINER" >/dev/null 2>&1 || true
  if (( MODEL_STOPPED == 1 )); then
    # The canonical controller uses its own model lock. Release the independent
    # benchmark lock before invoking it so interrupted runs cannot deadlock.
    flock -u 9 || true
    exec 9>&-
    if SHINRAI_WS_ROOT="$LIVE_ROOT" "$RESTORE" product >"$OUTPUT_ROOT/restore.log" 2>&1; then
      jq -n \
        --arg restored_at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
        --arg live_root "$LIVE_ROOT" \
        '{restored:true,restored_at:$restored_at,live_root:$live_root}' \
        >"$OUTPUT_ROOT/restore.json"
    else
      jq -n \
        --arg attempted_at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
        --arg live_root "$LIVE_ROOT" \
        '{restored:false,attempted_at:$attempted_at,live_root:$live_root}' \
        >"$OUTPUT_ROOT/restore.json"
      printf '[llamacpp-concurrency-profile] CRITICAL: canonical product restoration failed; see %s\n' \
        "$OUTPUT_ROOT/restore.log" >&2
      exit 70
    fi
  fi
  exit "$exit_status"
}
trap restore_product EXIT INT TERM HUP

docker inspect llm-genius >/dev/null 2>&1 || die "canonical llm-genius container is absent"
[[ "$(docker inspect --format '{{.State.Running}}' llm-genius)" == "true" ]] \
  || die "canonical llm-genius container is not running"
curl -fsS "http://127.0.0.1:${MODEL_PORT}/health" >/dev/null \
  || die "canonical llm-genius health check failed before benchmark"

jq -n \
  --arg profile "$PROFILE" \
  --arg source_root "$SOURCE_ROOT" \
  --arg live_root "$LIVE_ROOT" \
  --arg image "$IMAGE" \
  --arg image_id "$ACTUAL_IMAGE_ID" \
  --arg model "$ALIAS" \
  --arg weights "$WEIGHTS" \
  --arg projector "$PROJECTOR" \
  --argjson clients 20 \
  --argjson context_size "$CONTEXT_SIZE" \
  '{
    schema:"shinrai.inference-profile-run.v1",
    started_at:(now | todateiso8601),
    profile:$profile,
    engine:"llama.cpp-turboquant",
    source_root:$source_root,
    live_root:$live_root,
    image:$image,
    image_id:$image_id,
    model:$model,
    weights:$weights,
    projector:$projector,
    clients:$clients,
    context_size:$context_size,
    parallel_slots:20,
    continuous_batching:true,
    kv_unified:true,
    synthetic_only:true
  }' >"$OUTPUT_ROOT/run.json"
nvidia-smi --query-gpu=name,driver_version,memory.total,memory.used \
  --format=csv,noheader >"$OUTPUT_ROOT/gpu-before.csv"
docker inspect llm-genius >"$OUTPUT_ROOT/production-before.json"

log "draining the canonical generation container"
docker stop --time 30 llm-genius >/dev/null
MODEL_STOPPED=1

log "starting exact production artifact with 20 continuous-batching slots and ${CONTEXT_SIZE}-token per-slot context"
docker run -d \
  --name "$BENCHMARK_CONTAINER" \
  --gpus all \
  --network llm-stack-net \
  --label 'shinrai.gpu-model=benchmark' \
  --label "shinrai.gpu-profile=llamacpp-$PROFILE" \
  --health-cmd 'curl -sf http://127.0.0.1:8080/health || exit 1' \
  --health-interval 5s \
  --health-timeout 5s \
  --health-retries 60 \
  --health-start-period 30s \
  -p "127.0.0.1:${MODEL_PORT}:8080" \
  -v "$MODEL_ROOT:/models:ro" \
  "$IMAGE" \
  -m "/models/$WEIGHTS" \
  --mmproj "/models/$PROJECTOR" \
  --alias "$ALIAS" \
  -ngl 999 -fa on -c "$CONTEXT_SIZE" -np 20 --cont-batching --kv-unified \
  -ctk turbo4 -ctv turbo4 \
  -b 2048 -ub 2048 --cache-reuse 256 --reasoning-budget -1 \
  --temp 1.0 --top-p 0.95 --top-k 64 \
  --jinja --chat-template-file "/models/$TEMPLATE" \
  --image-max-tokens 1120 --offline --no-ui \
  --metrics --slots -t 6 -tb 6 --host 0.0.0.0 --port 8080 >/dev/null

READY=0
for _ in $(seq 1 180); do
  if curl -fsS "http://127.0.0.1:${MODEL_PORT}/health" >/dev/null 2>&1; then
    MODELS="$(curl -fsS "http://127.0.0.1:${MODEL_PORT}/v1/models" 2>/dev/null || true)"
    if jq -e --arg alias "$ALIAS" '.data[]? | select(.id == $alias)' <<<"$MODELS" >/dev/null 2>&1; then
      READY=1
      break
    fi
  fi
  [[ "$(docker inspect --format '{{.State.Running}}' "$BENCHMARK_CONTAINER" 2>/dev/null || true)" == "true" ]] \
    || break
  sleep 2
done
[[ "$READY" == "1" ]] || die "20-slot llama.cpp profile did not prove health and model identity"

SLOTS="$(curl -fsS "http://127.0.0.1:${MODEL_PORT}/slots")"
[[ "$(jq 'length' <<<"$SLOTS")" == "20" ]] || die "server did not expose exactly 20 execution slots"
jq -e --argjson context "$CONTEXT_SIZE" 'all(.[]; .n_ctx == $context)' <<<"$SLOTS" >/dev/null \
  || die "server slot context differs from the admitted profile"
printf '%s\n' "$SLOTS" >"$OUTPUT_ROOT/slots.json"

node "$HARNESS" \
  --engine llama.cpp-turboquant \
  --profile "$PROFILE" \
  --endpoint "http://127.0.0.1:${MODEL_PORT}/v1/chat/completions" \
  --model "$ALIAS" \
  --clients 20 \
  --repetitions 3 \
  --warmups 2 \
  --max-tokens 128 \
  --timeout-ms 180000 \
  --prompt-chars 4096 \
  --gpu-sample-ms 250 \
  --output "$OUTPUT_ROOT/report.json"

jq -s '.[0] * {
  completed_at:(now | todateiso8601),
  benchmark_summary:.[1].summary
}' "$OUTPUT_ROOT/run.json" "$OUTPUT_ROOT/report.json" >"$OUTPUT_ROOT/run-complete.json"
mv -f "$OUTPUT_ROOT/run-complete.json" "$OUTPUT_ROOT/run.json"
log "sealed report written to $OUTPUT_ROOT/report.json; restoring canonical product plane"
