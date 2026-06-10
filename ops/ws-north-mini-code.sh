#!/usr/bin/env bash
# ws-north-mini-code.sh — download + serve + smoke-test Cohere North-Mini-Code-1.0 on WS.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Uses heimann/North-Mini-Code-1.0-GGUF (Q4_K_M, cohere2_moe) converted from the official
# CohereLabs/North-Mini-Code-1.0 weights. Requires llama.cpp with cohere2_moe support.
#
# VRAM: ~19 GB on GPU — mutually exclusive with llm-genius on a 48 GB card.
# For production switching use ops/ws-llm-switch.sh (always binds :8003).
#
# Usage (on WS as dev):
#   bash ops/ws-north-mini-code.sh download   # fetch GGUF to E: archive
#   bash ops/ws-north-mini-code.sh smoke      # ephemeral test on :8010 (optional)
#   bash ops/ws-llm-switch.sh north           # production: North on :8003, genius stopped
set -euo pipefail

HF_REPO="${NORTH_GGUF_REPO:-heimann/North-Mini-Code-1.0-GGUF}"
HF_FILE="${NORTH_GGUF_FILE:-north-mini-code-Q4_K_M.gguf}"
ARCHIVE_DIR="${NORTH_ARCHIVE_DIR:-/mnt/e/ai/models/north-mini-code-gguf}"
SERVE_DIR="${NORTH_SERVE_DIR:-/mnt/d/models/north-mini-code}"
PORT="${NORTH_PORT:-8010}"   # ephemeral test port; production uses ws-llm-switch.sh → :8003
CONTAINER="${NORTH_CONTAINER:-llm-north-code}"
LLM_STACK_DIR="${LLM_STACK_DIR:-/mnt/d/projects/shinrai-ws/deploy/llm-stack}"
GENIUS_CONTAINER="${GENIUS_CONTAINER:-llm-genius}"

log() { printf '[north-mini-code] %s\n' "$*"; }
die() { printf '[north-mini-code] ERROR: %s\n' "$*" >&2; exit 1; }

ensure_hf() {
  export PATH="${HOME}/.local/bin:${PATH:-}"
  if command -v huggingface-cli >/dev/null 2>&1; then
    return
  fi
  local venv="${HOME}/.shinrai/hf-venv"
  if [[ ! -x "$venv/bin/huggingface-cli" ]]; then
    log "bootstrapping huggingface-cli venv…"
    python3 -m venv "$venv"
    "$venv/bin/pip" install -q huggingface_hub hf_transfer
  fi
  export PATH="$venv/bin:$PATH"
}

download_wget() {
  local url="https://huggingface.co/${HF_REPO}/resolve/main/${HF_FILE}"
  mkdir -p "$ARCHIVE_DIR" "$SERVE_DIR"
  if [[ -f "$ARCHIVE_DIR/$HF_FILE" ]]; then
    log "already present: $ARCHIVE_DIR/$HF_FILE ($(du -h "$ARCHIVE_DIR/$HF_FILE" | cut -f1))"
  else
    log "downloading $url → $ARCHIVE_DIR (≈18.6 GB, resumable)…"
    wget -c -O "$ARCHIVE_DIR/$HF_FILE" "$url"
  fi
  ln -sfn "$ARCHIVE_DIR/$HF_FILE" "$SERVE_DIR/$HF_FILE"
  log "serve path: $SERVE_DIR/$HF_FILE"
}

download() {
  if command -v wget >/dev/null 2>&1; then
    download_wget
    return
  fi
  ensure_hf
  mkdir -p "$ARCHIVE_DIR" "$SERVE_DIR"
  if [[ -f "$ARCHIVE_DIR/$HF_FILE" ]]; then
    log "already present: $ARCHIVE_DIR/$HF_FILE ($(du -h "$ARCHIVE_DIR/$HF_FILE" | cut -f1))"
  else
    log "downloading $HF_REPO/$HF_FILE → $ARCHIVE_DIR (≈18.6 GB)…"
    HF_HUB_ENABLE_HF_TRANSFER=1 huggingface-cli download "$HF_REPO" "$HF_FILE" --local-dir "$ARCHIVE_DIR"
  fi
  ln -sfn "$ARCHIVE_DIR/$HF_FILE" "$SERVE_DIR/$HF_FILE"
  log "serve path: $SERVE_DIR/$HF_FILE"
}

llamacpp_image() {
  if [[ -n "${NORTH_LLAMACPP_IMAGE:-}" ]]; then
    echo "$NORTH_LLAMACPP_IMAGE"
    return
  fi
  if docker image inspect llama-cpp-cohere2:cuda >/dev/null 2>&1; then
    echo "llama-cpp-cohere2:cuda"
    return
  fi
  if [[ -f "$LLM_STACK_DIR/.env" ]]; then
    # shellcheck disable=SC1090
    source "$LLM_STACK_DIR/.env"
  fi
  echo "${LLAMACPP_IMAGE:-ghcr.io/ggml-org/llama.cpp:server-cuda}"
}

stop_genius_if_running() {
  if docker ps --format '{{.Names}}' | grep -qx "$GENIUS_CONTAINER"; then
    log "stopping $GENIUS_CONTAINER to free VRAM for North-Mini-Code…"
    docker stop "$GENIUS_CONTAINER" >/dev/null
    GENIUS_WAS_RUNNING=1
  fi
}

restart_genius_if_needed() {
  if [[ "${GENIUS_WAS_RUNNING:-0}" == 1 ]]; then
    log "restarting $GENIUS_CONTAINER…"
    docker start "$GENIUS_CONTAINER" >/dev/null
  fi
}

up() {
  [[ -f "$ARCHIVE_DIR/$HF_FILE" ]] || [[ -f "$SERVE_DIR/$HF_FILE" ]] || die "model missing — run: $0 download"
  local img
  img="$(llamacpp_image)"
  stop_genius_if_running
  trap restart_genius_if_needed EXIT

  docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
  log "ephemeral test — starting $CONTAINER on 127.0.0.1:$PORT (production: ws-llm-switch.sh north)…"
  local model_path="/north-archive/$HF_FILE"
  docker run -d --name "$CONTAINER" --gpus all \
    --network llm-stack-net \
    -p "127.0.0.1:${PORT}:8080" \
    -v "$ARCHIVE_DIR:/north-archive:ro" \
    "$img" \
    -m "$model_path" \
    --alias north-mini-code \
    -ngl 999 -fa on -c 8192 -np 1 -ctk q8_0 -ctv q8_0 \
    --jinja --temp 1.0 --top-p 0.95 \
    -t 6 --host 0.0.0.0 --port 8080

  for _ in $(seq 1 90); do
    if curl -fsS "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1; then
      log "healthy on :$PORT"
      smoke
      log "DONE — North-Mini-Code live at http://127.0.0.1:$PORT/v1 (genius restarted)"
      docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
      return 0
    fi
    sleep 3
  done
  docker logs "$CONTAINER" --tail 40 >&2 || true
  die "failed to become healthy — see docker logs $CONTAINER"
}

smoke() {
  log "smoke: coding prompt via /v1/chat/completions…"
  local resp
  resp="$(curl -fsS "http://127.0.0.1:${PORT}/v1/chat/completions" \
    -H 'Content-Type: application/json' \
    -d '{
      "model": "north-mini-code",
      "messages": [{"role":"user","content":"Write a Python function is_palindrome(s) that ignores case and non-alphanumeric chars. Code only, no explanation."}],
      "max_tokens": 256,
      "temperature": 1.0,
      "top_p": 0.95
    }')"
  echo "$resp" | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['choices'][0]['message']['content'][:800])"
  log "smoke OK"
}

case "${1:-up}" in
  download) download ;;
  up)       download; up ;;
  smoke)    smoke ;;
  *)        die "usage: $0 {download|up|smoke}" ;;
esac
