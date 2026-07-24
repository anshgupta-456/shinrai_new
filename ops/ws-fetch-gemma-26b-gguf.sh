#!/usr/bin/env bash
# Fetch the last qualified 26B QAT GGUF plus a separately pinned official chat
# template atomically, then create the exclusive-controller registry.
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
SOURCE="${SHINRAI_GEMMA26_SOURCE:-$REPO/deploy/exclusive-gpu-models/gemma-26b-gguf-compatible-source.json}"
MODEL_ROOT="${SHINRAI_MODEL_ROOT:-/mnt/d/models}"
OUTPUT_REGISTRY="${SHINRAI_GEMMA26_REGISTRY:-/home/dev/.shinrai/model-runtime/gemma26b-llamacpp-registry.json}"
LOCK_FILE="${SHINRAI_GEMMA26_FETCH_LOCK:-$MODEL_ROOT/.gemma26-gguf-fetch.lock}"

log() { printf '[gemma26-gguf-fetch] %s\n' "$*"; }
die() { printf '[gemma26-gguf-fetch] ERROR: %s\n' "$*" >&2; exit 1; }
require_command() { command -v "$1" >/dev/null 2>&1 || die "$1 is required"; }
safe_relative_path() { [[ -n "$1" && "$1" != /* && "$1" != *'..'* ]] || die "unsafe model path"; }

for command in curl jq sha256sum stat flock mktemp; do require_command "$command"; done
[[ -f "$SOURCE" && ! -L "$SOURCE" ]] || die "missing source manifest: $SOURCE"
[[ -d "$MODEL_ROOT" && ! -L "$MODEL_ROOT" ]] || die "missing model root: $MODEL_ROOT"
exec 9>"$LOCK_FILE"
flock -x 9

model_id="$(jq -er '.model_id' "$SOURCE")"
revision="$(jq -er '.revision' "$SOURCE")"
relative="$(jq -er '.path' "$SOURCE")"
weights_name="$(jq -er '.weights_filename' "$SOURCE")"
projector_name="$(jq -er '.projector_filename' "$SOURCE")"
expected_weights_size="$(jq -er '.weights_size' "$SOURCE")"
expected_projector_size="$(jq -er '.projector_size' "$SOURCE")"
expected_weights_sha="$(jq -er '.weights_sha256' "$SOURCE")"
expected_projector_sha="$(jq -er '.projector_sha256' "$SOURCE")"
template_repository="$(jq -er '.chat_template.repository' "$SOURCE")"
template_revision="$(jq -er '.chat_template.revision' "$SOURCE")"
template_name="$(jq -er '.chat_template.filename' "$SOURCE")"
expected_template_size="$(jq -er '.chat_template.size' "$SOURCE")"
expected_template_sha="$(jq -er '.chat_template.sha256' "$SOURCE")"
safe_relative_path "$relative"
safe_relative_path "$weights_name"
safe_relative_path "$projector_name"
safe_relative_path "$template_name"
[[ "$template_repository" =~ ^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$ ]] || die "unsafe chat-template repository"
[[ "$template_revision" =~ ^[a-f0-9]{40}$ ]] || die "unsafe chat-template revision"
target="$MODEL_ROOT/$relative"
parent="$(dirname "$target")"
if [[ -e "$parent" ]]; then
  [[ -d "$parent" && ! -L "$parent" ]] || die "model parent is not a regular directory: $parent"
else
  mkdir -p "$parent"
fi

download_url="https://huggingface.co/${model_id}/resolve/${revision}"
template_url="https://huggingface.co/${template_repository}/resolve/${template_revision}"

verify_exact_file() {
  local path="$1" label="$2" expected_size="$3" expected_sha="$4" actual_size actual_sha
  [[ -f "$path" && ! -L "$path" ]] || die "$label is missing or not a regular file: $path"
  actual_size="$(stat -c %s "$path")"
  [[ "$actual_size" == "$expected_size" ]] || die "$label size does not match source manifest"
  actual_sha="$(sha256sum "$path" | cut -d ' ' -f 1)"
  [[ "$actual_sha" == "$expected_sha" ]] || die "$label SHA-256 does not match source manifest"
}

if [[ -e "$target" ]]; then
  [[ -d "$target" && ! -L "$target" ]] || die "qualified model target is not a regular directory: $target"
  log "adopting the existing qualified 26B directory after full byte verification"
else
  stage="$(mktemp -d "$parent/.26b-a4b.download.XXXXXX")"
  trap 'rm -rf "$stage"' EXIT
  log "downloading $model_id at pinned revision $revision"
  for filename in "$weights_name" "$projector_name"; do
    curl --ipv4 --fail --location --retry 6 --retry-all-errors --connect-timeout 20 \
      --continue-at - --output "$stage/$filename" "$download_url/$filename?download=true"
  done
  verify_exact_file "$stage/$weights_name" "weights" "$expected_weights_size" "$expected_weights_sha"
  verify_exact_file "$stage/$projector_name" "projector" "$expected_projector_size" "$expected_projector_sha"
  mv "$stage" "$target"
  trap - EXIT
fi

weights="$target/$weights_name"
projector="$target/$projector_name"
template="$target/$template_name"
verify_exact_file "$weights" "weights" "$expected_weights_size" "$expected_weights_sha"
verify_exact_file "$projector" "projector" "$expected_projector_size" "$expected_projector_sha"

if [[ ! -e "$template" ]]; then
  template_stage="$(mktemp "$target/.chat-template.XXXXXX")"
  trap 'rm -f "$template_stage"' EXIT
  curl --ipv4 --fail --location --retry 6 --retry-all-errors --connect-timeout 20 \
    --output "$template_stage" "$template_url/$template_name?download=true"
  verify_exact_file "$template_stage" "chat template" "$expected_template_size" "$expected_template_sha"
  chmod 0444 "$template_stage" 2>/dev/null || log "chat template host mode is DrvFS-managed; relying on hash verification and read-only mounts"
  mv "$template_stage" "$template"
  trap - EXIT
fi
verify_exact_file "$template" "chat template" "$expected_template_size" "$expected_template_sha"

artifact_tmp="$(mktemp "$target/.shinrai-artifact.XXXXXX")"
jq -n --arg model_id "$model_id" --arg revision "$revision" --arg weights_sha "$expected_weights_sha" --arg projector_sha "$expected_projector_sha" \
  --arg template_repository "$template_repository" --arg template_revision "$template_revision" --arg template_sha "$expected_template_sha" \
  --arg verified_at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  '{state:"verified",model_id:$model_id,revision:$revision,weights_sha256:$weights_sha,projector_sha256:$projector_sha,chat_template:{repository:$template_repository,revision:$template_revision,sha256:$template_sha},verified_at:$verified_at}' >"$artifact_tmp"
chmod 0444 "$artifact_tmp" 2>/dev/null || log "artifact record host mode is DrvFS-managed; relying on hash verification and read-only mounts"
mv "$artifact_tmp" "$target/.shinrai-artifact.json"

weights_size="$expected_weights_size"
projector_size="$expected_projector_size"
template_size="$expected_template_size"
weights_sha="$expected_weights_sha"
projector_sha="$expected_projector_sha"
template_sha="$expected_template_sha"

registry_tmp="$(mktemp "$(dirname "$OUTPUT_REGISTRY")/.gemma26-registry.XXXXXX")"
jq -n \
  --arg engine "$(jq -er '.llama_runtime.engine' "$SOURCE")" \
  --arg image "$(jq -er '.llama_runtime.image' "$SOURCE")" \
  --arg image_id "$(jq -r '.llama_runtime.image_id // empty' "$SOURCE")" \
  --arg cuda_architecture "$(jq -er '.llama_runtime.cuda_architecture' "$SOURCE")" \
  --arg weights_path "$relative/$weights_name" --argjson weights_size "$weights_size" --arg weights_sha "$weights_sha" \
  --arg projector_path "$relative/$projector_name" --argjson projector_size "$projector_size" --arg projector_sha "$projector_sha" \
  --arg template_path "$relative/$template_name" --argjson template_size "$template_size" --arg template_sha "$template_sha" \
  --arg template_repository "$template_repository" --arg template_revision "$template_revision" \
  --argjson context_size "$(jq -er '.llama_runtime.context_size' "$SOURCE")" \
  --argjson aggregate_context_capacity "$(jq -er '.llama_runtime.aggregate_context_capacity' "$SOURCE")" \
  --argjson per_slot_context_size "$(jq -er '.llama_runtime.per_slot_context_size' "$SOURCE")" \
  --argjson parallel "$(jq -er '.llama_runtime.parallel' "$SOURCE")" \
  --argjson continuous_batching "$(jq -er '.llama_runtime.continuous_batching' "$SOURCE")" \
  --arg cache_k "$(jq -er '.llama_runtime.cache_type_k' "$SOURCE")" \
  --arg cache_v "$(jq -er '.llama_runtime.cache_type_v' "$SOURCE")" \
  --argjson image_tokens "$(jq -er '.llama_runtime.image_max_tokens' "$SOURCE")" \
  '{serving_runtime:({engine:$engine,image:$image,cuda_architecture:$cuda_architecture} + (if $image_id == "" then {} else {image_id:$image_id} end)),production:{weights:{path:$weights_path,size:$weights_size,sha256:$weights_sha},projector:{path:$projector_path,size:$projector_size,sha256:$projector_sha},chat_template:{path:$template_path,size:$template_size,sha256:$template_sha,source:{repository:$template_repository,revision:$template_revision}},runtime:{context_size:$context_size,aggregate_context_capacity:$aggregate_context_capacity,per_slot_context_size:$per_slot_context_size,parallel:$parallel,continuous_batching:$continuous_batching,cache_type_k:$cache_k,cache_type_v:$cache_v,image_max_tokens:$image_tokens,chat_template_source:"pinned_file"}}}' >"$registry_tmp"
chmod 0644 "$registry_tmp"
mv -f "$registry_tmp" "$OUTPUT_REGISTRY"
log "verified current 26B GGUF is ready at $target"
log "controller registry written to $OUTPUT_REGISTRY"
