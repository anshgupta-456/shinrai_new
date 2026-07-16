#!/usr/bin/env bash
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
REGISTRY="${SHINRAI_MODEL_REGISTRY:-$REPO/deploy/llm-stack/model-registry.json}"
MODEL_ROOT="${SHINRAI_MODEL_ROOT:-/mnt/d/models}"
MODE="${1:-stage}"

log() { printf '[retrieval-models] %s\n' "$*"; }
die() { printf '[retrieval-models] ERROR: %s\n' "$*" >&2; exit 1; }

for command in curl jq realpath sha256sum stat; do
  command -v "$command" >/dev/null || die "$command is required"
done
[[ "$MODE" == "stage" || "$MODE" == "verify" ]] || die "usage: $0 {stage|verify}"
[[ -f "$REGISTRY" && ! -L "$REGISTRY" ]] || die "missing regular model registry"
[[ -d "$MODEL_ROOT" && ! -L "$MODEL_ROOT" ]] || die "missing regular model root"
MODEL_ROOT="$(realpath "$MODEL_ROOT")"

temporary_files=()
cleanup() {
  if ((${#temporary_files[@]})); then rm -f "${temporary_files[@]}"; fi
}
trap cleanup EXIT

verify_file() {
  local path="$1" size="$2" digest="$3" label="$4"
  [[ -f "$path" && ! -L "$path" ]] || die "$label is not a regular file: $path"
  [[ "$(stat -c %s "$path")" == "$size" ]] || die "$label size mismatch"
  [[ "$(sha256sum "$path" | cut -d ' ' -f 1)" == "$digest" ]] || die "$label SHA-256 mismatch"
}

validate_directory_path() {
  local directory="$1" label="$2" relative current next component canonical
  local -a components
  [[ "$directory" == "$MODEL_ROOT"/* ]] || die "$label target escapes model root"
  relative="${directory#"$MODEL_ROOT"/}"
  IFS='/' read -r -a components <<<"$relative"
  current="$MODEL_ROOT"
  for component in "${components[@]}"; do
    next="$current/$component"
    [[ ! -L "$next" ]] || die "$label target escapes model root or has a symlink component"
    if [[ -e "$next" ]]; then
      [[ -d "$next" ]] || die "$label target parent is not a directory"
      canonical="$(realpath "$next")"
      [[ "$canonical" == "$next" && "$canonical" == "$MODEL_ROOT"/* ]] \
        || die "$label target escapes model root or has a symlink component"
    fi
    current="$next"
  done
}

stage_entry() {
  local query="$1" label="$2" repository revision relative expected_size expected_sha
  local destination directory canonical_directory filename url temporary
  repository="$(jq -er "$query.source.repository" "$REGISTRY")"
  revision="$(jq -er "$query.source.revision" "$REGISTRY")"
  relative="$(jq -er "$query.path" "$REGISTRY")"
  expected_size="$(jq -er "$query.size" "$REGISTRY")"
  expected_sha="$(jq -er "$query.sha256" "$REGISTRY")"
  [[ "$repository" =~ ^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$ ]] || die "$label repository is unsafe"
  [[ "$revision" =~ ^[a-f0-9]{40}$ ]] || die "$label revision is not pinned"
  [[ "$relative" =~ ^[A-Za-z0-9._/-]+$ && "$relative" != /* && "/$relative/" != *"/../"* && "/$relative/" != *"/./"* ]] || die "$label path is unsafe"
  [[ "$expected_size" =~ ^[1-9][0-9]*$ && "$expected_sha" =~ ^[a-f0-9]{64}$ ]] || die "$label registry contract is invalid"

  destination="$MODEL_ROOT/$relative"
  directory="$(dirname "$destination")"
  # Walk every existing component before install is allowed to create the
  # missing suffix. This is portable across the WS and the Mac review host.
  validate_directory_path "$directory" "$label"
  # /mnt/d is DrvFS on the canonical WS and rejects Unix mode changes even
  # though it permits directory creation. Integrity is enforced by exact
  # size/SHA-256 plus read-only container mounts, not host mode bits.
  mkdir -p "$directory"
  [[ ! -L "$directory" && ! -L "$destination" ]] || die "$label target cannot use symlinks"
  canonical_directory="$(realpath "$directory")"
  [[ "$canonical_directory" == "$directory" && "$canonical_directory" == "$MODEL_ROOT"/* ]] \
    || die "$label target escapes model root or has a symlink component"

  if [[ -e "$destination" ]]; then
    verify_file "$destination" "$expected_size" "$expected_sha" "$label"
    log "$label already verified: $expected_sha"
    return
  fi
  [[ "$MODE" == "stage" ]] || die "$label is missing: $destination"

  filename="$(basename "$relative")"
  url="https://huggingface.co/$repository/resolve/$revision/$filename?download=true"
  temporary="$(mktemp "$directory/.${filename}.download.XXXXXX")"
  temporary_files+=("$temporary")
  log "downloading pinned $label ($expected_size bytes)"
  curl --fail --location --silent --show-error \
    --retry 4 --retry-all-errors --connect-timeout 30 \
    --output "$temporary" "$url"
  verify_file "$temporary" "$expected_size" "$expected_sha" "$label download"
  chmod 0444 "$temporary" 2>/dev/null || log "$label host mode is DrvFS-managed; relying on hash verification and read-only mounts"
  mv "$temporary" "$destination"
  temporary_files=()
  log "$label installed and verified: $expected_sha"
}

stage_entry '.retrieval.embedding' 'BGE-M3 embedding model'
stage_entry '.retrieval.reranker' 'BGE reranker model'
log "retrieval contract PASS"
