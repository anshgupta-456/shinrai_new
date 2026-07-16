#!/usr/bin/env bash
# One public host command for all exclusive WS model selections.
set -euo pipefail

RUNTIME_DIR="${SHINRAI_MODEL_RUNTIME_DIR:-/home/dev/.shinrai/model-runtime}"
VLLM_CONTROLLER="$RUNTIME_DIR/ws-exclusive-vllm-switch.sh"
LLAMA_CONTROLLER="$RUNTIME_DIR/ws-exclusive-model-switch.sh"
VLLM_REGISTRY="$RUNTIME_DIR/vllm-model-registry.json"
GEMMA26_REGISTRY="$RUNTIME_DIR/gemma26b-llamacpp-registry.json"

die() { printf '[exclusive-model-router] ERROR: %s\n' "$*" >&2; exit 1; }
[[ -x "$VLLM_CONTROLLER" ]] || die "missing vLLM controller: $VLLM_CONTROLLER"

case "${1:-status}" in
  activate)
    [[ $# -eq 2 ]] || die "usage: $0 activate {26b-a4b|e2b|e4b|12b}"
    case "$2" in
      26b-a4b|shinrai-genius)
        [[ -x "$LLAMA_CONTROLLER" && -f "$GEMMA26_REGISTRY" ]] || die "26B is still downloading or has not passed artifact verification"
        exec env SHINRAI_MODEL_REGISTRY="$GEMMA26_REGISTRY" "$LLAMA_CONTROLLER" activate 26b-a4b
        ;;
      e2b|e4b|12b|shinrai-gemma-4-e2b|shinrai-gemma-4-e4b|shinrai-gemma-4-12b)
        exec env SHINRAI_VLLM_MODEL_REGISTRY="$VLLM_REGISTRY" "$VLLM_CONTROLLER" activate "$2"
        ;;
      *) die "unknown profile: $2" ;;
    esac
    ;;
  list)
    if [[ -f "$GEMMA26_REGISTRY" ]]; then
      env SHINRAI_VLLM_MODEL_REGISTRY="$VLLM_REGISTRY" "$VLLM_CONTROLLER" list |
        jq '.profiles += [{profile:"26b-a4b",alias:"shinrai-genius",engine:"llama.cpp",status:"ready"}] | del(.unsupported_profiles["26b-a4b"])'
    else
      exec env SHINRAI_VLLM_MODEL_REGISTRY="$VLLM_REGISTRY" "$VLLM_CONTROLLER" list
    fi
    ;;
  status|stop)
    exec env SHINRAI_VLLM_MODEL_REGISTRY="$VLLM_REGISTRY" "$VLLM_CONTROLLER" "$1"
    ;;
  *) die "usage: $0 {activate <profile>|status|stop|list}" ;;
esac
