#!/usr/bin/env bash
# ws-qwen9b-vision.sh — Qwen3.5-9B multimodal fast tier (:8009) with TurboQuant KV.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Co-resident with genius (:8003) + qwopus (:8004). Serves:
#   • Standalone Factory Open Design engineering executor
#   • Factory SketchIR Worker (FACTORY_VISION_BACKEND=qwen9b)
#   • Doc/PDF → markdown lane (SHINRAI_QWEN9B_DOC_URL / FACTORY_QWEN9B_DOC_URL)
#
# Requires: llama-cpp-turboquant:cuda (same image as genius phase-2) + staged GGUFs.
set -euo pipefail

NAME="${QWEN9B_CONTAINER:-llm-qwen9b}"
PORT="${QWEN9B_PORT:-8009}"
MODELS_DIR="${QWEN9B_MODELS_DIR:-/mnt/d/models}"
MODEL_DIR="${QWEN9B_MODEL_DIR:-/mnt/d/models/qwen35-9b}"
IMAGE="${QWEN9B_IMAGE:-${GENIUS_LLAMACPP_IMAGE:-llama-cpp-turboquant:cuda}}"
CTX="${QWEN9B_CTX:-32768}"
NP="${QWEN9B_NP:-1}"
KV_K="${QWEN9B_KV_K:-turbo4}"
KV_V="${QWEN9B_KV_V:-turbo4}"
ALIAS="${QWEN9B_ALIAS:-qwen35-9b-vision}"
# JSON/sketch + doc markdown: thinking OFF (Qwen3.5 reasons-first; burns budget).
TEMPLATE_KWARGS='{"enable_thinking":false}'

log() { printf '[ws-qwen9b] %s\n' "$*"; }
die() { printf '[ws-qwen9b] ERROR: %s\n' "$*" >&2; exit 1; }

command -v docker >/dev/null || die "docker missing"
docker network inspect llm-stack-net >/dev/null 2>&1 || die "llm-stack-net missing"

resolve_gguf() {
  local kind="$1" glob="$2"
  local hit
  hit="$(compgen -G "$MODEL_DIR"/"$glob" 2>/dev/null | grep -v mmproj | head -1 || true)"
  if [[ "$kind" == "mmproj" ]]; then
    hit="$(compgen -G "$MODEL_DIR"/"$glob" 2>/dev/null | grep mmproj | head -1 || true)"
  fi
  [[ -n "$hit" ]] || die "$kind GGUF missing under $MODEL_DIR — run ops/ws-qwen9b-models-stage.sh"
  printf '/models/qwen35-9b/%s' "$(basename "$hit")"
}

MAIN="$(resolve_gguf main '*Q4_K_M*.gguf')"
MMPROJ="$(resolve_gguf mmproj '*mmproj*.gguf')"
# Fallback globs if unsloth naming differs
if [[ ! -f "${MODEL_DIR}/$(basename "$MAIN")" ]]; then
  MAIN="$(resolve_gguf main '*.gguf')"
fi

if docker ps --format '{{.Names}}' | grep -qx "$NAME"; then
  if curl -fsS "http://127.0.0.1:${PORT}/v1/models" >/dev/null 2>&1; then
    log "already healthy on :$PORT"
    exit 0
  fi
  log "unhealthy container — recreating"
fi
docker rm -f "$NAME" >/dev/null 2>&1 || true

docker image inspect "$IMAGE" >/dev/null 2>&1 || die "image $IMAGE missing — build llama-cpp-turboquant:cuda on WS"

before="$(nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader 2>/dev/null || echo '?')"
log "GPU before: $before — launching $NAME TurboQuant KV ${KV_K}/${KV_V} ctx=$CTX…"
log "model=$MAIN mmproj=$MMPROJ"

docker run -d --name "$NAME" --gpus all \
  --restart on-failure:0 \
  --network llm-stack-net \
  --network-alias llm-qwen9b \
  -p "127.0.0.1:${PORT}:8080" \
  -v "${MODELS_DIR}:/models:ro" \
  "$IMAGE" \
  -m "$MAIN" \
  --mmproj "$MMPROJ" \
  --alias "$ALIAS" \
  --chat-template-kwargs "$TEMPLATE_KWARGS" \
  -ngl 999 -fa on -c "$CTX" -np "$NP" \
  -ctk "$KV_K" -ctv "$KV_V" \
  --jinja --reasoning-format deepseek --reasoning-budget 0 \
  -t 6 --host 0.0.0.0 --port 8080

for _ in $(seq 1 90); do
  if curl -fsS "http://127.0.0.1:${PORT}/v1/models" >/dev/null 2>&1; then
    docker update --restart unless-stopped "$NAME" >/dev/null 2>&1 || true
    log "healthy on :$PORT alias=$ALIAS GPU after: $(nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader 2>/dev/null)"
    exit 0
  fi
  sleep 3
done
docker logs "$NAME" --tail 40 >&2 || true
docker rm -f "$NAME" >/dev/null 2>&1 || true
die "health check failed on :$PORT (VRAM? lower QWEN9B_CTX or free GPU)"
