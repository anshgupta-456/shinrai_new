#!/usr/bin/env bash
# ws-fetch-vllm-native-models.sh — atomic, revision-pinned native vLLM fetches.
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
REGISTRY="${SHINRAI_VLLM_MODEL_REGISTRY:-$REPO/deploy/exclusive-gpu-models/vllm-model-registry.json}"
MODEL_ROOT="${SHINRAI_MODEL_ROOT:-/mnt/d/models}"
LOCK_FILE="${SHINRAI_VLLM_FETCH_LOCK:-$MODEL_ROOT/.vllm-native-fetch.lock}"

log() { printf '[vllm-native-fetch] %s\n' "$*"; }
die() { printf '[vllm-native-fetch] ERROR: %s\n' "$*" >&2; exit 1; }
require_command() { command -v "$1" >/dev/null 2>&1 || die "$1 is required"; }
safe_relative_path() { [[ -n "$1" && "$1" != /* && "$1" != *'..'* ]] || die "unsafe model path"; }

for command in docker hf jq flock mktemp; do require_command "$command"; done
[[ -f "$REGISTRY" && ! -L "$REGISTRY" ]] || die "missing regular registry: $REGISTRY"
[[ -d "$MODEL_ROOT" && ! -L "$MODEL_ROOT" ]] || die "missing regular model root: $MODEL_ROOT"
exec 9>"$LOCK_FILE"
flock -x 9

query_for() {
  case "$1" in
    e2b) printf '%s' '.profiles.e2b' ;;
    e4b) printf '%s' '.profiles.e4b' ;;
    12b) printf '%s' '.profiles["12b"]' ;;
    *) die "unknown profile: $1 (use e2b, e4b, or 12b)" ;;
  esac
}

fetch() {
  local profile="$1" query model_id revision relative target parent stage artifact
  query="$(query_for "$profile")"
  model_id="$(jq -er "$query.model_id" "$REGISTRY")"
  revision="$(jq -er "$query.revision" "$REGISTRY")"
  relative="$(jq -er "$query.path" "$REGISTRY")"
  safe_relative_path "$relative"
  target="$MODEL_ROOT/$relative"
  parent="$(dirname "$target")"
  if [[ -e "$parent" ]]; then
    [[ -d "$parent" && ! -L "$parent" ]] || die "model parent is not a regular directory: $parent"
  else
    mkdir -p "$parent"
  fi

  if [[ -e "$target" ]]; then
    artifact="$target/.shinrai-artifact.json"
    if [[ -f "$artifact" && ! -L "$artifact" ]] && jq -e --arg model "$model_id" --arg revision "$revision" \
      '.state == "verified" and .model_id == $model and .revision == $revision' "$artifact" >/dev/null; then
      log "$profile already verified at $target"
      return 0
    fi
    die "$target already exists without the expected verified attestation; inspect it instead of overwriting it"
  fi

  stage="$(mktemp -d "$parent/.${profile}.download.XXXXXX")"
  trap 'rm -rf "$stage"' RETURN
  log "downloading $model_id at pinned revision $revision"
  hf download "$model_id" --revision "$revision" --local-dir "$stage" --max-workers 8
  hf cache verify "$model_id" --revision "$revision" --local-dir "$stage" --fail-on-missing-files
  [[ -f "$stage/config.json" && -f "$stage/model.safetensors" ]] || die "$profile download lacks required vLLM files"
  jq -n --arg model_id "$model_id" --arg revision "$revision" --arg profile "$profile" \
    --arg verified_at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    '{state:"verified",model_id:$model_id,revision:$revision,profile:$profile,verified_at:$verified_at}' >"$stage/.shinrai-artifact.json"
  mv "$stage" "$target"
  trap - RETURN
  log "$profile is verified and ready at $target"
}

pull_runtime() {
  local image
  image="$(jq -er '.runtime.image' "$REGISTRY")"
  [[ "$image" == *@sha256:* ]] || die "runtime image must be pinned by digest"
  log "pulling vLLM runtime $image"
  docker pull "$image"
}

case "${1:-all}" in
  all) pull_runtime; fetch e2b; fetch e4b; fetch 12b ;;
  e2b|e4b|12b) pull_runtime; fetch "$1" ;;
  --no-pull) shift; [[ $# -eq 1 ]] || die "usage: $0 --no-pull {e2b|e4b|12b}"; fetch "$1" ;;
  *) die "usage: $0 {all|e2b|e4b|12b|--no-pull <profile>}" ;;
esac
