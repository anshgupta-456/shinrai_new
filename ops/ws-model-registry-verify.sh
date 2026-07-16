#!/usr/bin/env bash
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
REGISTRY="${SHINRAI_MODEL_REGISTRY:-$REPO/deploy/llm-stack/model-registry.json}"
CONTRACT="${SHINRAI_MODEL_CONTRACT:-$REPO/projects/Shinrai-Design/legal/model-contract.json}"
MODEL_ROOT="${SHINRAI_MODEL_ROOT:-/mnt/d/models}"
MODE="${1:-production}"

log() { printf '[model-registry] %s\n' "$*"; }
die() { printf '[model-registry] ERROR: %s\n' "$*" >&2; exit 1; }

command -v jq >/dev/null || die "jq is required"
command -v sha256sum >/dev/null || die "sha256sum is required"
command -v realpath >/dev/null || die "realpath is required"
[[ -f "$REGISTRY" && ! -L "$REGISTRY" ]] || die "missing regular registry: $REGISTRY"
[[ -f "$CONTRACT" && ! -L "$CONTRACT" ]] || die "missing regular Shinrai Design model contract: $CONTRACT"
[[ -d "$MODEL_ROOT" && ! -L "$MODEL_ROOT" ]] || die "missing regular model root: $MODEL_ROOT"
MODEL_ROOT="$(realpath -e "$MODEL_ROOT")"

jq -e --slurpfile contract "$CONTRACT" '
  $contract[0] as $approved |
  .schema_version == 1 and
  $approved.schema_version == 2 and
  .release == $approved.source.release and
  .production.alias == $approved.alias and
  .production.artifact_digest == $approved.artifact_digest and
  .production.modalities == $approved.modalities and
  .production.source.repository == $approved.source.repository and
  .production.source.revision == $approved.source.revision and
  .production.chat_template.source.repository == $approved.chat_template.repository and
  .production.chat_template.source.revision == $approved.chat_template.revision and
  .production.chat_template.size == $approved.chat_template.size and
  ("sha256:" + .production.chat_template.sha256) == $approved.chat_template.sha256 and
  (.production.chat_template.path | endswith("/" + $approved.chat_template.filename)) and
  .serving_runtime == $approved.serving_runtime and
  .production.runtime == $approved.configuration and
  .production.weights.size == $approved.weights.size and
  ("sha256:" + .production.weights.sha256) == $approved.weights.sha256 and
  (.production.weights.path | endswith("/" + $approved.weights.filename)) and
  .production.projector.size == $approved.multimodal_projection.size and
  ("sha256:" + .production.projector.sha256) == $approved.multimodal_projection.sha256 and
  (.production.projector.path | endswith("/" + $approved.multimodal_projection.filename))
' "$REGISTRY" >/dev/null || die "model registry differs from the committed Shinrai Design model contract"

verify_entry() {
  local query="$1" label="$2" rel expected_size expected_sha path canonical_path actual_size actual_sha
  rel="$(jq -er "$query.path" "$REGISTRY")"
  expected_size="$(jq -er "$query.size" "$REGISTRY")"
  expected_sha="$(jq -er "$query.sha256" "$REGISTRY")"
  [[ -n "$rel" && "$rel" != /* && "$rel" =~ ^[A-Za-z0-9._/-]+$ ]] || die "$label has unsafe path"
  [[ "/$rel/" != *"/../"* && "/$rel/" != *"/./"* ]] || die "$label has unsafe path segments"
  path="$MODEL_ROOT/$rel"
  [[ -f "$path" && ! -L "$path" ]] || die "$label is missing or not a regular file: $path"
  canonical_path="$(realpath -e "$path")"
  [[ "$canonical_path" == "$path" && "$canonical_path" == "$MODEL_ROOT/"* ]] \
    || die "$label resolves through a symlink or outside the model root"
  actual_size="$(stat -c %s "$path")"
  [[ "$actual_size" == "$expected_size" ]] || die "$label size mismatch: $actual_size != $expected_size"
  actual_sha="$(sha256sum "$path" | cut -d ' ' -f 1)"
  [[ "$actual_sha" == "$expected_sha" ]] || die "$label SHA-256 mismatch"
  log "$label verified: $actual_sha"
}

verify_entry '.production.weights' 'shinrai-genius weights'
verify_entry '.production.projector' 'shinrai-genius projector'
verify_entry '.production.chat_template' 'shinrai-genius chat template'

if [[ "$MODE" == "runtime" || "$MODE" == "all" ]]; then
  verify_entry '.retrieval.embedding' 'embedding model'
  verify_entry '.retrieval.reranker' 'reranker model'
elif [[ "$MODE" != "production" ]]; then
  die "usage: $0 {production|runtime|all}"
fi

if [[ "$MODE" == "all" ]]; then
  verify_entry '.evaluation_only."12b".weights' 'Gemma 4 12B weights'
  verify_entry '.evaluation_only."12b".projector' 'Gemma 4 12B projector'
  verify_entry '.evaluation_only.e4b.weights' 'Gemma 4 E4B weights'
  verify_entry '.evaluation_only.e4b.projector' 'Gemma 4 E4B projector'
  verify_entry '.evaluation_only.e2b.weights' 'Gemma 4 E2B weights'
  verify_entry '.evaluation_only.e2b.projector' 'Gemma 4 E2B projector'
fi

log "$MODE contract PASS"
