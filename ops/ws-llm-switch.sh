#!/usr/bin/env bash
# ws-llm-switch.sh — the ONE place to switch which GPU chat model serves :8003 (the 48GB card).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# WS LAW: the live product co-resides genius (:8003) + qwopus (:8004) + qwen9b vision (:8009).
# Eval modes stop ALL chat models (mutual exclusion). embed (:8220) + rerank (:8221) ALWAYS stay up.
# Every `switch` STOPS ALL chat models first (true mutual exclusion), then starts the chosen one.
#
# MODEL REGISTRY (add a model = add one case below + one line in `list`):
#   product   Gemma-4 26B-A4B QAT genius (:8003) + Qwopus 4B (:8004) + Qwen3.5-9B vision (:8009).
#   genius    Gemma-4 26B-A4B QAT genius only (:8003). The correctness brain (text+vision+voice, JA-深).
#   qwopus    Qwopus 4B fast-lane only (:8004). Low-stakes synthesis / web-research / triage.
#   north     Cohere North-Mini-Code (:8003). Eval alternate (coding).
#   coder     gemma-4-12B-coder (fable5/composer2.5) (:8003). DEV/EVAL coding alternate.
#             ⚠ NOT a product genius: English-only (no JA → fails the moat) + NOT safety-aligned.
#             Use for kaizen/forge dev loops + coding evals ONLY — never wired to tenant surfaces.
#   qwen9b    Qwen3.5-9B vision fast tier only (:8009). Doc OCR + Factory SketchIR Worker.
#   dev       CO-RESIDENT: qwopus 4B in the genius slot (:8003 + alias llm-genius) + qwopus fast-lane
#             (:8004) + the 12B coder (:8005). The 26B is OFF, so the live product keeps running on the
#             4B (degraded JA-depth — see §4 genius-switch eval) while the coder serves open-codex on the
#             Mac. The one mode where two GPU chat models co-reside by design; `product` restores the 26B.
#
# Usage (on WS as dev):
#   bash ops/ws-llm-switch.sh product     # restore the live product (genius + qwopus)
#   bash ops/ws-llm-switch.sh coder       # eval the 12B coder (STOPS the product — genius+qwopus down)
#   bash ops/ws-llm-switch.sh status | list
#   ⚠ Switching to an eval model takes the PRODUCT DOWN. Switch back with `product` when done.
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
WS_DEV_HOME="/home/dev"
CHAT_PORT="${SHINRAI_CHAT_PORT:-8003}"
ACTIVE_FILE="${SHINRAI_ACTIVE_LLM:-${WS_DEV_HOME}/.shinrai/active-llm}"
MODELS_DIR="${SHINRAI_MODELS_DIR:-/mnt/d/models}"
LLAMACPP_IMAGE="${SHINRAI_LLAMACPP_IMAGE:-ghcr.io/ggml-org/llama.cpp@sha256:1c4ff61ab157cdaee20dcae39860394384e5e9703c8848a33d2e40d68b6df0fa}"

# llm-stack (compose) — for the genius + embed/rerank.
LLM_STACK_DIR=""
LLM_ENV_FILE=""
for c in "$WS_DEV_HOME/projects/shinrai-ws/deploy/llm-stack" "$REPO/deploy/llm-stack"; do
  [[ -f "$c/docker-compose.yml" ]] || continue
  LLM_STACK_DIR="$c"; [[ -f "$c/.env" ]] && LLM_ENV_FILE="$c/.env"; break
done
LLM_STACK_DIR="${LLM_STACK_DIR:-$WS_DEV_HOME/projects/shinrai-ws/deploy/llm-stack}"
LLM_ENV_FILE="${LLM_ENV_FILE:-$LLM_STACK_DIR/.env}"

GENIUS_CONTAINER=llm-genius
QWOPUS_CONTAINER=llm-qwopus
QWOPUS_GENIUS_CONTAINER=llm-qwopus-genius   # `dev` mode: qwopus serving the GENIUS slot (:8003 + alias llm-genius)
NORTH_CONTAINER=llm-north-code
CODER_CONTAINER=llm-coder
QWEN9B_CONTAINER=llm-qwen9b
CODER_DEV_PORT="${CODER_DEV_PORT:-8005}"     # `dev` mode runs the coder here (co-resident; product owns :8003/:8004)
# every GPU chat container the switcher owns (mutual exclusion stops them all):
CHAT_CONTAINERS=("$GENIUS_CONTAINER" "$QWOPUS_CONTAINER" "$QWOPUS_GENIUS_CONTAINER" "$NORTH_CONTAINER" "$CODER_CONTAINER" "$QWEN9B_CONTAINER")

# north (eval alternate) specifics
NORTH_ARCHIVE="${NORTH_ARCHIVE_DIR:-/mnt/e/ai/models/north-mini-code-gguf}"
NORTH_GGUF="${NORTH_GGUF_FILE:-north-mini-code-Q4_K_M.gguf}"
NORTH_IMAGE="${NORTH_LLAMACPP_IMAGE:-llama-cpp-cohere2:cuda}"
# coder (12B gemma-4 coder) specifics
CODER_GGUF="${CODER_GGUF_FILE:-gemma4-coder/gemma4-coding-Q6_K.gguf}"
CODER_CTX="${CODER_CTX:-32768}"

log() { printf '[ws-llm-switch] %s\n' "$*"; }
die() { printf '[ws-llm-switch] ERROR: %s\n' "$*" >&2; exit 1; }
command -v docker >/dev/null || die "docker missing"

ensure_retrieval_stack() {
  curl -fsS http://127.0.0.1:8220/health >/dev/null 2>&1 && curl -fsS http://127.0.0.1:8221/health >/dev/null 2>&1 && return
  [[ -f "$LLM_ENV_FILE" ]] || die "embed/rerank down and $LLM_ENV_FILE missing"
  docker compose --env-file "$LLM_ENV_FILE" -f "$LLM_STACK_DIR/docker-compose.yml" up -d embed rerank >/dev/null
}

# mutual exclusion: stop EVERY GPU chat model (compose-managed genius via `stop`, others via `rm -f`).
stop_all_chat() {
  log "stopping all chat models (mutual exclusion)…"
  docker stop "$GENIUS_CONTAINER" >/dev/null 2>&1 || true   # compose-managed 26B → stop (not rm)
  for c in "$QWOPUS_CONTAINER" "$QWOPUS_GENIUS_CONTAINER" "$NORTH_CONTAINER" "$CODER_CONTAINER" "$QWEN9B_CONTAINER"; do
    docker rm -f "$c" >/dev/null 2>&1 || true
  done
}

wait_health() {  # $1 = port
  local url="http://127.0.0.1:${1}/health"
  for _ in $(seq 1 120); do curl -fsS "$url" >/dev/null 2>&1 && return 0; sleep 3; done
  return 1
}
wait_models() {  # $1 = port (some llama.cpp builds expose /v1/models before /health)
  for _ in $(seq 1 120); do curl -fsS "http://127.0.0.1:${1}/v1/models" >/dev/null 2>&1 && return 0; sleep 3; done
  return 1
}

start_genius() {
  ensure_retrieval_stack
  log "starting Gemma genius ($GENIUS_CONTAINER) on :$CHAT_PORT…"
  local compose=(docker compose -f "$LLM_STACK_DIR/docker-compose.yml")
  [[ -f "$LLM_ENV_FILE" ]] && compose+=(--env-file "$LLM_ENV_FILE")
  "${compose[@]}" up -d --force-recreate llm-genius
  wait_health "$CHAT_PORT" || die "$GENIUS_CONTAINER failed health on :$CHAT_PORT"
  log "genius up — http://127.0.0.1:${CHAT_PORT}/v1 (alias shinrai-genius)"
}

start_qwopus() {
  local snap="$REPO/ops/ws-qwopus-fastlane.sh"
  # run via `bash` (it is committed 644, not +x) — require EXISTENCE, not the exec bit.
  [[ -f "$snap" ]] || die "ws-qwopus-fastlane.sh missing at $snap"
  log "starting Qwopus fast-lane (:8004) via ws-qwopus-fastlane.sh…"
  bash "$snap"
}

start_qwen9b() {
  local snap="$REPO/ops/ws-qwen9b-vision.sh"
  [[ -f "$snap" ]] || die "ws-qwen9b-vision.sh missing at $snap"
  log "starting Qwen3.5-9B vision fast tier (:8009) via ws-qwen9b-vision.sh…"
  bash "$snap"
}

# generic GGUF chat-server launcher (north/coder/any future single-file GGUF).
# run_gguf <container> <image> <mount-spec> <model-path> <alias> <port> <extra args...>
run_gguf() {
  local name="$1" image="$2" mount="$3" model="$4" alias="$5" port="$6"; shift 6
  docker image inspect "$image" >/dev/null 2>&1 || die "image $image missing"
  docker rm -f "$name" >/dev/null 2>&1 || true
  log "starting $name ($alias) on :$port…"
  docker run -d --name "$name" --gpus all --network llm-stack-net --restart on-failure:0 \
    -p "127.0.0.1:${port}:8080" -v "$mount" "$image" \
    -m "$model" --alias "$alias" -ngl 999 --host 0.0.0.0 --port 8080 "$@"
  wait_models "$port" || { docker logs "$name" --tail 40 >&2; die "$name failed to come up on :$port"; }
  docker update --restart unless-stopped "$name" >/dev/null 2>&1 || true
  log "$name up — http://127.0.0.1:${port}/v1 (alias $alias)"
}

start_north() {
  [[ -f "$NORTH_ARCHIVE/$NORTH_GGUF" ]] || die "North GGUF missing — run ops/ws-north-mini-code.sh download"
  ensure_retrieval_stack
  run_gguf "$NORTH_CONTAINER" "$NORTH_IMAGE" "$NORTH_ARCHIVE:/north-archive:ro" \
    "/north-archive/$NORTH_GGUF" "north-mini-code" "$CHAT_PORT" \
    -fa on -c 16384 -np 1 --jinja --temp 1.0 --top-p 0.95 -t 6
}

start_coder() {  # $1 = port (default :8003 chat slot; `dev` mode passes :8005 to co-reside with the product)
  local port="${1:-$CHAT_PORT}"
  [[ -f "$MODELS_DIR/$CODER_GGUF" ]] || die "coder GGUF missing at $MODELS_DIR/$CODER_GGUF (still downloading?)"
  ensure_retrieval_stack
  # text-only gemma-4 12B coder. KV QUANTIZED q8_0/q4_0 (genius-style, -fa on required). This model
  # REASONS-then-answers, so --reasoning-format deepseek routes the CoT to reasoning_content and the
  # answer to content (without it, short prompts return EMPTY content — the qwopus thinking-on bug).
  run_gguf "$CODER_CONTAINER" "$LLAMACPP_IMAGE" "$MODELS_DIR:/models:ro" \
    "/models/$CODER_GGUF" "gemma4-coder" "$port" \
    -fa on -ctk "${CODER_KV_K:-q8_0}" -ctv "${CODER_KV_V:-q4_0}" \
    -c "$CODER_CTX" -np 1 --jinja --reasoning-format deepseek \
    --reasoning-budget "${CODER_REASONING_BUDGET:--1}" --temp 0.6 --top-p 0.95
}

# `dev` mode: run the PRODUCT on the qwopus 4B (26B OFF) so the 12B coder can co-reside.
# A SECOND qwopus takes the genius slot — host :8003 (runtime path) + net-alias llm-genius
# (the BE's service-name path) → the live product transparently runs on the 4B, degraded but
# functional. np 1 (vs the product's np 2) halves KV so all three models fit on the 48GB card.
# dev ctx is trimmed 128k→64k np1: a degraded dev brain doesn't need 128k, and the trim keeps
# all THREE models (2×qwopus + 12B coder) on the 48GB card with real headroom (~25GB used, was 47).
start_qwopus_genius() {
  local snap="$REPO/ops/ws-qwopus-fastlane.sh"
  [[ -f "$snap" ]] || die "ws-qwopus-fastlane.sh missing at $snap"
  log "starting Qwopus in the GENIUS slot (:$CHAT_PORT + alias llm-genius) — 26B OFF, product on 4B…"
  QWOPUS_CONTAINER="$QWOPUS_GENIUS_CONTAINER" QWOPUS_PORT="$CHAT_PORT" \
    QWOPUS_NET_ALIAS=llm-genius QWOPUS_NP="${DEV_GENIUS_NP:-1}" QWOPUS_CTX="${DEV_GENIUS_CTX:-65536}" \
    bash "$snap"
}

start_dev() {
  ensure_retrieval_stack
  start_qwopus_genius                                                  # :8003 + alias llm-genius → product brain (4B)
  QWOPUS_CTX="${DEV_FASTLANE_CTX:-65536}" QWOPUS_NP="${DEV_FASTLANE_NP:-1}" start_qwopus  # :8004 → fast lane (trimmed)
  start_coder "$CODER_DEV_PORT"                                        # :8005 → the 12B coder for open-codex
}

record() { mkdir -p "$(dirname "$ACTIVE_FILE")"; echo "$1" >"$ACTIVE_FILE"; }

show_status() {
  echo "active (recorded): $( [[ -f "$ACTIVE_FILE" ]] && cat "$ACTIVE_FILE" || echo unknown )"
  echo "chat endpoint:     http://127.0.0.1:${CHAT_PORT}/v1"
  docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}' | grep -E "NAMES|${GENIUS_CONTAINER}|${QWOPUS_CONTAINER}|${QWOPUS_GENIUS_CONTAINER}|${NORTH_CONTAINER}|${CODER_CONTAINER}|${QWEN9B_CONTAINER}|llm-embed|llm-rerank" || true
  nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader 2>/dev/null || true
}

list_models() {
  cat <<'L'
registered models (ws-llm-switch.sh <name>):
  product   genius (:8003) + qwopus (:8004) + qwen9b (:8009)   THE LIVE PRODUCT (default)
  genius    Gemma-4 26B-A4B QAT genius (:8003)         correctness brain, JA-深, vision
  qwopus    Qwopus 4B fast-lane (:8004)                low-stakes synthesis / web-research
  qwen9b    Qwen3.5-9B vision (:8009)                  doc OCR + Factory SketchIR Worker (TurboQuant KV)
  north     Cohere North-Mini-Code (:8003)             eval alternate (coding)
  coder     gemma-4-12B-coder (:8003)                  DEV/EVAL coding only — English, NOT safety-aligned, never product
  dev       qwopus-as-genius (:8003) + qwopus (:8004)
            + 12B coder (:8005)                        CO-RESIDENT: product on the 4B (26B OFF) + coder for open-codex
L
}

case "${1:-status}" in
  product)            stop_all_chat; start_genius; start_qwopus; start_qwen9b; record product;  show_status ;;
  genius|gemma|shinrai-genius) stop_all_chat; start_genius; record genius;        show_status ;;
  qwopus|fastlane|fast)        stop_all_chat; start_qwopus; record qwopus;        show_status ;;
  qwen9b|qwen35|qwen-9b)       stop_all_chat; start_qwen9b; record qwen9b;        show_status ;;
  north|north-mini-code)       stop_all_chat; start_north;  record north;         show_status ;;
  coder|gemma-coder|gemma4-coder) stop_all_chat; start_coder; record coder;       show_status ;;
  dev|coresident|coder-live)      stop_all_chat; start_dev;   record dev;          show_status ;;
  status)             show_status ;;
  list)               list_models ;;
  *) die "usage: $0 {product|genius|qwopus|qwen9b|north|coder|dev|status|list}" ;;
esac
