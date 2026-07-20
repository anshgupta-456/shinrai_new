#!/usr/bin/env bash
set -euo pipefail

FACTORY_ENV="${FACTORY_OPEN_DESIGN_ENV:-/home/dev/.shinrai/factory-open-design.env}"
SHARED_ENV="${SHINRAI_LLM_ENV_FILE:-/home/dev/projects/shinrai-ws/deploy/llm-stack/.env}"

die() { printf '[model-env-migrate] ERROR: %s\n' "$*" >&2; exit 1; }
log() { printf '[model-env-migrate] %s\n' "$*"; }

file_uid() {
  stat -c %u "$1" 2>/dev/null || stat -f %u "$1"
}

file_mode() {
  stat -c %a "$1" 2>/dev/null || stat -f %Lp "$1"
}

trusted_file() {
  local path="$1"
  [[ -f "$path" && ! -L "$path" ]] || die "expected a regular non-symlink file: $path"
  [[ "$(file_uid "$path")" == "$(id -u)" ]] || die "file is not owned by the current operator: $path"
}

trusted_file "$FACTORY_ENV"
trusted_file "$SHARED_ENV"

factory_keys=(
  FACTORY_MODEL_TOPOLOGY FACTORY_LLAMACPP_IMAGE FACTORY_LLAMACPP_IMAGE_ID FACTORY_MODEL_ROOT
  FACTORY_GENIUS_MODEL_PATH FACTORY_GENIUS_MMPROJ_PATH FACTORY_GENIUS_CHAT_TEMPLATE_PATH
  FACTORY_GENIUS_WEIGHTS_SHA256 FACTORY_GENIUS_MMPROJ_SHA256
  FACTORY_GENIUS_ARTIFACT_DIGEST FACTORY_EMBED_MODEL_PATH
  FACTORY_RERANK_MODEL_PATH
)

factory_value() {
  case "$1" in
    FACTORY_MODEL_TOPOLOGY) printf '%s' 'umbrella' ;;
    FACTORY_LLAMACPP_IMAGE) printf '%s' 'shinrai/llama.cpp-turboquant:f272689' ;;
    FACTORY_LLAMACPP_IMAGE_ID) printf '%s' 'sha256:b7d403de5a2ca19c2d760386f1def391bb24c98f729cfdc4f9e23419efe7b5a3' ;;
    FACTORY_MODEL_ROOT) printf '%s' '/mnt/d/models' ;;
    FACTORY_GENIUS_MODEL_PATH) printf '%s' '/models/gemma-4/qualified/26b-a4b-compatible-2026-07-14/gemma-4-26B_q4_0-it.gguf' ;;
    FACTORY_GENIUS_MMPROJ_PATH) printf '%s' '/models/gemma-4/qualified/26b-a4b-compatible-2026-07-14/gemma-4-26B-it-mmproj.gguf' ;;
    FACTORY_GENIUS_CHAT_TEMPLATE_PATH) printf '%s' '/models/gemma-4/qualified/26b-a4b-compatible-2026-07-14/chat_template.jinja' ;;
    FACTORY_GENIUS_WEIGHTS_SHA256) printf '%s' '4c856523d61d77922dbc0b26753a6bf6208e5d69d80db0c04dcd776832d054c5' ;;
    FACTORY_GENIUS_MMPROJ_SHA256) printf '%s' 'd8e2de16e17515d9061b23c9a002715f996f9e0c87b93a9354264611bfab9239' ;;
    FACTORY_GENIUS_ARTIFACT_DIGEST) printf '%s' 'f0aa6288cc3e20c0f25e50b0700a0aac90440def0f478071a43d6be714d1133f' ;;
    FACTORY_EMBED_MODEL_PATH) printf '%s' '/models/retrieval/2026-07-16/bge-m3-FP16.gguf' ;;
    FACTORY_RERANK_MODEL_PATH) printf '%s' '/models/retrieval/2026-07-16/bge-reranker-v2-m3-FP16.gguf' ;;
    *) return 1 ;;
  esac
}

shared_keys=(LLAMACPP_IMAGE ASR_DEVICE)

shared_value() {
  case "$1" in
    LLAMACPP_IMAGE) printf '%s' 'shinrai/llama.cpp-turboquant:f272689' ;;
    ASR_DEVICE) printf '%s' 'cpu' ;;
    *) return 1 ;;
  esac
}

umask 077
factory_tmp="$(mktemp "${FACTORY_ENV}.tmp.XXXXXX")"
shared_tmp="$(mktemp "${SHARED_ENV}.tmp.XXXXXX")"
cleanup() { rm -f "$factory_tmp" "$shared_tmp"; }
trap cleanup EXIT

seen_factory=" "
while IFS= read -r line || [[ -n "$line" ]]; do
  key="${line%%=*}"
  if desired_value="$(factory_value "$key")"; then
    if [[ "$seen_factory" != *" $key "* ]]; then
      printf '%s=%s\n' "$key" "$desired_value" >>"$factory_tmp"
      seen_factory+="$key "
    fi
  else
    printf '%s\n' "$line" >>"$factory_tmp"
  fi
done <"$FACTORY_ENV"

for key in "${factory_keys[@]}"; do
  if [[ "$seen_factory" != *" $key "* ]]; then
    printf '%s=%s\n' "$key" "$(factory_value "$key")" >>"$factory_tmp"
  fi
done

seen_shared=" "
while IFS= read -r line || [[ -n "$line" ]]; do
  key="${line%%=*}"
  case "$key" in
    GENIUS_LLAMACPP_IMAGE|GENIUS_CACHE_TYPE_K|GENIUS_CACHE_TYPE_V) continue ;;
  esac
  if desired_value="$(shared_value "$key")"; then
    if [[ "$seen_shared" != *" $key "* ]]; then
      printf '%s=%s\n' "$key" "$desired_value" >>"$shared_tmp"
      seen_shared+="$key "
    fi
  else
    printf '%s\n' "$line" >>"$shared_tmp"
  fi
done <"$SHARED_ENV"

for key in "${shared_keys[@]}"; do
  if [[ "$seen_shared" != *" $key "* ]]; then
    printf '%s=%s\n' "$key" "$(shared_value "$key")" >>"$shared_tmp"
  fi
done

chmod "$(file_mode "$FACTORY_ENV")" "$factory_tmp"
chmod "$(file_mode "$SHARED_ENV")" "$shared_tmp"
mv -f "$factory_tmp" "$FACTORY_ENV"
mv -f "$shared_tmp" "$SHARED_ENV"
trap - EXIT

log "migrated non-secret Factory model fields to umbrella topology"
log "pinned the shared llama.cpp runtime, kept ASR on CPU, and removed retired TurboQuant override fields"
