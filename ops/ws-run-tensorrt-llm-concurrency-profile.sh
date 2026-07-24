#!/usr/bin/env bash
# Qualify TensorRT-LLM in-flight batching on the pinned native Gemma 4
# checkpoint, then restore the canonical production plane on every exit path.
set -euo pipefail

SOURCE_ROOT="${SHINRAI_BENCHMARK_SOURCE_ROOT:-/home/dev/projects/shinrai-ws}"
LIVE_ROOT="${SHINRAI_LIVE_ROOT:-/home/dev/projects/shinrai-ws}"
MODEL_ROOT="${SHINRAI_MODEL_ROOT:-/mnt/d/models}"
PROFILE="${1:-}"
OUTPUT_ROOT="${2:-}"
BENCHMARK_CONTAINER="shinrai-inference-benchmark-tensorrt-llm"
MODEL_PORT="8003"
LOCK_FILE="${SHINRAI_BENCHMARK_LOCK:-/home/dev/.shinrai/inference-benchmark.lock}"
MODEL_REGISTRY="$SOURCE_ROOT/deploy/exclusive-gpu-models/vllm-model-registry.json"
HARNESS="$SOURCE_ROOT/ops/ws-inference-concurrency-benchmark.mjs"
RESTORE="$LIVE_ROOT/ops/ws-llm-switch.sh"
IMAGE="nvcr.io/nvidia/tensorrt-llm/release@sha256:82f376129e24d13b0457eb5669bdc50f469e9e7afa4755fdd5179c9b8c9023c3"
MODEL_STOPPED=0

log() { printf '[tensorrt-llm-concurrency-profile] %s\n' "$*"; }
die() { printf '[tensorrt-llm-concurrency-profile] ERROR: %s\n' "$*" >&2; exit 1; }
require_command() { command -v "$1" >/dev/null 2>&1 || die "$1 is required"; }

for command in curl docker flock jq node nvidia-smi; do require_command "$command"; done
[[ "$PROFILE" == "12b-pytorch-fp8-32k" ]] \
  || die "usage: $0 12b-pytorch-fp8-32k /absolute/output/root"
[[ -n "$OUTPUT_ROOT" && "$OUTPUT_ROOT" == /* && ! -e "$OUTPUT_ROOT" ]] \
  || die "output root must be a new absolute path"
[[ "$SOURCE_ROOT" == /* && -d "$SOURCE_ROOT" && ! -L "$SOURCE_ROOT" ]] || die "invalid source root"
[[ "$LIVE_ROOT" == /* && -d "$LIVE_ROOT" && ! -L "$LIVE_ROOT" ]] || die "invalid live root"
[[ "$MODEL_ROOT" == /* && -d "$MODEL_ROOT" && ! -L "$MODEL_ROOT" ]] || die "invalid model root"
[[ -f "$MODEL_REGISTRY" && ! -L "$MODEL_REGISTRY" && -f "$HARNESS" && ! -L "$HARNESS" ]] \
  || die "missing benchmark source contract"
[[ -x "$RESTORE" && ! -L "$RESTORE" ]] || die "missing canonical restore controller"

umask 077
install -d -m 0700 "$(dirname "$LOCK_FILE")" "$OUTPUT_ROOT"
exec 9>"$LOCK_FILE"
flock -n 9 || die "another inference benchmark is active"

IMAGE_ID="$(docker image inspect --format '{{.Id}}' "$IMAGE" 2>/dev/null || true)"
EXPECTED_DIGEST="${IMAGE##*@}"
[[ "$IMAGE_ID" == "$EXPECTED_DIGEST" ]] || die "TensorRT-LLM image does not match the pinned digest"
QUERY='.profiles["12b"]'
ALIAS="$(jq -er "$QUERY.alias" "$MODEL_REGISTRY")"
MODEL_ID="$(jq -er "$QUERY.model_id" "$MODEL_REGISTRY")"
REVISION="$(jq -er "$QUERY.revision" "$MODEL_REGISTRY")"
RELATIVE="$(jq -er "$QUERY.path" "$MODEL_REGISTRY")"
[[ "$RELATIVE" != /* && "$RELATIVE" != *'..'* ]] || die "unsafe model path"
MODEL_PATH="$MODEL_ROOT/$RELATIVE"
ARTIFACT="$MODEL_PATH/.shinrai-artifact.json"
[[ -d "$MODEL_PATH" && ! -L "$MODEL_PATH" && -f "$MODEL_PATH/config.json" && -f "$MODEL_PATH/model.safetensors" ]] \
  || die "native model directory is incomplete"
[[ -f "$ARTIFACT" && ! -L "$ARTIFACT" ]] || die "native model attestation is missing"
jq -e --arg model_id "$MODEL_ID" --arg revision "$REVISION" \
  '.state == "verified" and .model_id == $model_id and .revision == $revision' "$ARTIFACT" >/dev/null \
  || die "native model attestation does not match the pinned revision"

restore_product() {
  local exit_status=$?
  trap - EXIT INT TERM HUP
  docker logs "$BENCHMARK_CONTAINER" >"$OUTPUT_ROOT/server.log" 2>&1 || true
  docker inspect "$BENCHMARK_CONTAINER" >"$OUTPUT_ROOT/container-inspect.json" 2>/dev/null || true
  docker rm -f "$BENCHMARK_CONTAINER" >/dev/null 2>&1 || true
  if (( MODEL_STOPPED == 1 )); then
    flock -u 9 || true
    exec 9>&-
    if SHINRAI_WS_ROOT="$LIVE_ROOT" "$RESTORE" product >"$OUTPUT_ROOT/restore.log" 2>&1; then
      jq -n --arg restored_at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --arg live_root "$LIVE_ROOT" \
        '{restored:true,restored_at:$restored_at,live_root:$live_root}' >"$OUTPUT_ROOT/restore.json"
    else
      jq -n --arg attempted_at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --arg live_root "$LIVE_ROOT" \
        '{restored:false,attempted_at:$attempted_at,live_root:$live_root}' >"$OUTPUT_ROOT/restore.json"
      printf '[tensorrt-llm-concurrency-profile] CRITICAL: canonical product restoration failed; see %s\n' \
        "$OUTPUT_ROOT/restore.log" >&2
      exit 70
    fi
  fi
  exit "$exit_status"
}
trap restore_product EXIT INT TERM HUP

[[ "$(docker inspect --format '{{.State.Running}}' llm-genius 2>/dev/null || true)" == "true" ]] \
  || die "canonical llm-genius container is not running"
curl -fsS "http://127.0.0.1:${MODEL_PORT}/health" >/dev/null \
  || die "canonical llm-genius health check failed before benchmark"

jq -n \
  --arg profile "$PROFILE" --arg source_root "$SOURCE_ROOT" --arg live_root "$LIVE_ROOT" \
  --arg image "$IMAGE" --arg image_id "$IMAGE_ID" --arg model "$ALIAS" \
  --arg model_id "$MODEL_ID" --arg revision "$REVISION" \
  '{
    schema:"shinrai.inference-profile-run.v1",
    started_at:(now | todateiso8601),
    profile:$profile,
    engine:"tensorrt-llm",
    backend:"pytorch",
    source_root:$source_root,
    live_root:$live_root,
    image:$image,
    image_id:$image_id,
    model:$model,
    model_id:$model_id,
    revision:$revision,
    clients:20,
    max_seq_len:32768,
    max_batch_size:20,
    max_num_tokens:4096,
    kv_cache_dtype:"fp8",
    chunked_prefill:true,
    synthetic_only:true,
    artifact_comparability:"native-12b-qualification-not-production-26b-gguf"
  }' >"$OUTPUT_ROOT/run.json"
nvidia-smi --query-gpu=name,driver_version,memory.total,memory.used \
  --format=csv,noheader >"$OUTPUT_ROOT/gpu-before.csv"
docker inspect llm-genius >"$OUTPUT_ROOT/production-before.json"

log "draining the canonical generation container"
docker stop --time 30 llm-genius >/dev/null
MODEL_STOPPED=1

log "starting pinned TensorRT-LLM 1.3.0rc16 with 20-request in-flight batching and FP8 KV"
docker run -d \
  --name "$BENCHMARK_CONTAINER" \
  --gpus all \
  --ipc host \
  --shm-size 16g \
  --ulimit memlock=-1 \
  --ulimit stack=67108864 \
  -e HF_HUB_OFFLINE=1 \
  -e TRANSFORMERS_OFFLINE=1 \
  --network llm-stack-net \
  --label 'shinrai.gpu-model=benchmark' \
  --label "shinrai.gpu-profile=tensorrt-llm-$PROFILE" \
  --health-cmd 'curl -sf http://127.0.0.1:8080/health || exit 1' \
  --health-interval 5s \
  --health-timeout 5s \
  --health-retries 120 \
  --health-start-period 90s \
  -p "127.0.0.1:${MODEL_PORT}:8080" \
  -v "$MODEL_ROOT:/models:ro" \
  "$IMAGE" \
  trtllm-serve serve "/models/$RELATIVE" \
  --backend pytorch \
  --host 0.0.0.0 \
  --port 8080 \
  --served_model_name "$ALIAS" \
  --max_batch_size 20 \
  --max_num_tokens 4096 \
  --max_seq_len 32768 \
  --free_gpu_memory_fraction 0.85 \
  --kv_cache_dtype fp8 \
  --enable_chunked_prefill \
  --reasoning_parser gemma4 \
  --tool_parser gemma4 \
  --no-telemetry >/dev/null

READY=0
for _ in $(seq 1 300); do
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
[[ "$READY" == "1" ]] || die "TensorRT-LLM profile did not prove health and model identity"

node "$HARNESS" \
  --engine tensorrt-llm \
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

jq -s '.[0] * {completed_at:(now | todateiso8601),benchmark_summary:.[1].summary}' \
  "$OUTPUT_ROOT/run.json" "$OUTPUT_ROOT/report.json" >"$OUTPUT_ROOT/run-complete.json"
mv -f "$OUTPUT_ROOT/run-complete.json" "$OUTPUT_ROOT/run.json"
log "sealed report written to $OUTPUT_ROOT/report.json; restoring canonical product plane"

