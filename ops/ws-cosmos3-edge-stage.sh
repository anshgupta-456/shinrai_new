#!/usr/bin/env bash
# Stage the exact, evaluation-only Cosmos3-Edge snapshot on the WS.
#
# The Hugging Face CLI has repeatedly stalled on this workstation. This
# downloader therefore uses the repository's immutable inventory and the Hub's
# revision-pinned HTTPS resolve endpoint directly. A persistent same-filesystem
# stage directory makes interrupted large-file downloads resumable; the final
# model path appears only after every declared byte has been verified.
set -euo pipefail

umask 077

EXPECTED_REPOSITORY="nvidia/Cosmos3-Edge"
EXPECTED_REVISION="6f58f6b4c91288838e60b6bcb2cc45d997e961de"
EXPECTED_DESTINATION="/mnt/d/models/cosmos3-edge/2026-07-20/${EXPECTED_REVISION}"
EXPECTED_ATTESTATION=".shinrai-artifact.json"
PACK_RELATIVE="projects/Shinrai-Capabilities/packs/physical-vision"

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
PACK_ROOT="$REPO/$PACK_RELATIVE"
PACK_MANIFEST="$PACK_ROOT/pack.yaml"
PROVENANCE="$PACK_ROOT/legal/model-provenance.json"
FINAL_DESTINATION="$EXPECTED_DESTINATION"

# Tests may relocate the immutable inputs and destination, but production
# executions never accept a caller-controlled repository, URL, revision, or
# model path.
if [[ "${SHINRAI_COSMOS_TEST_MODE:-0}" == "1" ]]; then
  REPO="${SHINRAI_COSMOS_TEST_REPO:?test repository is required}"
  PACK_ROOT="$REPO/$PACK_RELATIVE"
  PACK_MANIFEST="$PACK_ROOT/pack.yaml"
  PROVENANCE="$PACK_ROOT/legal/model-provenance.json"
  FINAL_DESTINATION="${SHINRAI_COSMOS_TEST_DESTINATION:?test destination is required}"
fi

PARENT="$(dirname "$FINAL_DESTINATION")"
STAGE="$PARENT/.${EXPECTED_REVISION}.stage"
LOCK_FILE="$PARENT/.cosmos3-edge-stage.lock"
ACTION="${1:-stage}"

log() { printf '[cosmos3-edge-stage] %s\n' "$*"; }
die() { printf '[cosmos3-edge-stage] ERROR: %s\n' "$*" >&2; exit 1; }

for command in curl flock jq sha256sum stat sync; do
  command -v "$command" >/dev/null 2>&1 || die "$command is required"
done
[[ "$ACTION" == "stage" || "$ACTION" == "verify" ]] || die "usage: $0 {stage|verify}"
[[ -f "$PACK_MANIFEST" && ! -L "$PACK_MANIFEST" ]] || die "missing regular pack manifest"
[[ -f "$PROVENANCE" && ! -L "$PROVENANCE" ]] || die "missing regular model provenance"

contract_repository="$(jq -er '.model_contract.repository' "$PACK_MANIFEST")"
contract_revision="$(jq -er '.model_contract.revision' "$PACK_MANIFEST")"
contract_path="$(jq -er '.model_contract.path' "$PACK_MANIFEST")"
contract_digest="$(jq -er '.model_contract.digest' "$PACK_MANIFEST")"
contract_attestation="$(jq -er '.model_contract.attestation_file' "$PACK_MANIFEST")"

[[ "$contract_repository" == "$EXPECTED_REPOSITORY" ]] || die "pack model repository is not approved"
[[ "$contract_revision" == "$EXPECTED_REVISION" ]] || die "pack model revision is not approved"
[[ "$contract_path" == "$EXPECTED_DESTINATION" ]] || die "pack model path is not the canonical WS destination"
[[ "$contract_digest" =~ ^sha256:[0-9a-f]{64}$ ]] || die "pack model digest is malformed"
[[ "$contract_attestation" == "$EXPECTED_ATTESTATION" ]] || die "pack attestation filename is not approved"

jq -e --arg repository "$EXPECTED_REPOSITORY" --arg revision "$EXPECTED_REVISION" '
  .schema == "shinrai.physical-vision.model-provenance.v1"
  and .model.repository == $repository
  and .model.revision == $revision
  and (.snapshot.manifest_digest | test("^sha256:[0-9a-f]{64}$"))
  and ((.snapshot.file_count | type) == "number")
  and (.snapshot.file_count > 0 and (.snapshot.file_count | floor) == .snapshot.file_count)
  and ((.snapshot.total_bytes | type) == "number")
  and (.snapshot.total_bytes > 0 and (.snapshot.total_bytes | floor) == .snapshot.total_bytes)
  and ((.snapshot.files | type) == "array" and (.snapshot.files | length) > 0)
  and all(.snapshot.files[];
    ((.path | type) == "string" and (.path | length) > 0)
    and ((.size | type) == "number")
    and (.size >= 0 and (.size | floor) == .size)
    and ((.sha256 | type) == "string" and (.sha256 | test("^[0-9a-f]{64}$"))))
' "$PROVENANCE" >/dev/null || die "model provenance contract is invalid"

inventory_digest="$(jq -er '.snapshot.manifest_digest' "$PROVENANCE")"
inventory_count="$(jq -er '.snapshot.file_count' "$PROVENANCE")"
inventory_bytes="$(jq -er '.snapshot.total_bytes' "$PROVENANCE")"
[[ "$inventory_digest" == "$contract_digest" ]] || die "pack and provenance artifact digests differ"
[[ "$(jq '.snapshot.files | length' "$PROVENANCE")" == "$inventory_count" ]] \
  || die "provenance file count differs from its inventory"
[[ "$(jq '[.snapshot.files[].size] | add' "$PROVENANCE")" == "$inventory_bytes" ]] \
  || die "provenance byte count differs from its inventory"
[[ "$(jq '[.snapshot.files[].path] | length == (unique | length)' "$PROVENANCE")" == "true" ]] \
  || die "provenance inventory contains duplicate paths"

# The pack contract defines its digest as UTF-8 compact canonical JSON with
# recursively sorted object keys and files sorted by path. Command substitution
# intentionally removes jq's one trailing newline before hashing.
canonical_inventory="$(LC_ALL=C jq -cS \
  --arg model_id "$EXPECTED_REPOSITORY" \
  --arg revision "$EXPECTED_REVISION" '
    {files:(.snapshot.files | sort_by(.path)), model_id:$model_id, revision:$revision}
  ' "$PROVENANCE")"
computed_inventory_digest="sha256:$(printf '%s' "$canonical_inventory" | sha256sum | awk '{print $1}')"
[[ "$computed_inventory_digest" == "$inventory_digest" ]] || die "canonical inventory digest mismatch"

safe_relative_path() {
  local path="$1" segment old_ifs
  [[ "$path" =~ ^[A-Za-z0-9._/-]+$ ]] || return 1
  [[ "$path" != /* && "$path" != */ && "$path" != *//* ]] || return 1
  old_ifs="$IFS"
  IFS='/'
  for segment in $path; do
    [[ "$segment" != "." && "$segment" != ".." && -n "$segment" ]] || { IFS="$old_ifs"; return 1; }
  done
  IFS="$old_ifs"
}

inventory_tsv="$(mktemp "${TMPDIR:-/tmp}/cosmos3-edge-inventory.XXXXXX")"
cleanup_inventory() { rm -f -- "$inventory_tsv"; }
trap cleanup_inventory EXIT
LC_ALL=C jq -r '.snapshot.files | sort_by(.path)[] | [.path, (.size | tostring), .sha256] | @tsv' \
  "$PROVENANCE" >"$inventory_tsv"

while IFS=$'\t' read -r relative _size _sha; do
  safe_relative_path "$relative" || die "unsafe inventory path: $relative"
done <"$inventory_tsv"

mkdir -p "$PARENT"
[[ -d "$PARENT" && ! -L "$PARENT" ]] || die "model parent is missing or is a symlink"
exec 9>"$LOCK_FILE"
flock -w 120 9 || die "another Cosmos3-Edge staging operation owns the lock"

filesystem_type="$(stat -f -c %T "$PARENT")"
case "$filesystem_type" in
  9p|v9fs|drvfs|fuseblk)
    mode_hardening="content_attested_ro_bind_required"
    ;;
  *)
    mode_hardening="filesystem_read_only"
    ;;
esac

assert_plain_parents() {
  local base="$1" relative="$2" segment old_ifs
  local cursor="$base"
  [[ -d "$base" && ! -L "$base" ]] || return 1
  old_ifs="$IFS"
  IFS='/'
  for segment in $relative; do
    cursor="$cursor/$segment"
    [[ ! -L "$cursor" ]] || { IFS="$old_ifs"; return 1; }
  done
  IFS="$old_ifs"
}

verify_file() {
  local root="$1" relative="$2" expected_size="$3" expected_sha="$4" path actual_size actual_sha
  path="$root/$relative"
  assert_plain_parents "$root" "$relative" || return 1
  [[ -f "$path" && ! -L "$path" ]] || return 1
  actual_size="$(stat -c %s "$path")"
  [[ "$actual_size" == "$expected_size" ]] || return 1
  actual_sha="$(sha256sum "$path" | awk '{print $1}')"
  [[ "$actual_sha" == "$expected_sha" ]]
}

verify_snapshot() {
  local root="$1" require_attestation="${2:-1}" relative size sha attestation
  [[ -d "$root" && ! -L "$root" ]] || die "snapshot is missing or unsafe: $root"
  while IFS=$'\t' read -r relative size sha; do
    verify_file "$root" "$relative" "$size" "$sha" || die "artifact verification failed: $relative"
  done <"$inventory_tsv"
  if [[ "$require_attestation" == "1" ]]; then
    attestation="$root/$EXPECTED_ATTESTATION"
    [[ -f "$attestation" && ! -L "$attestation" ]] || die "snapshot attestation is missing"
    jq -e \
      --arg repository "$EXPECTED_REPOSITORY" \
      --arg revision "$EXPECTED_REVISION" \
      --arg digest "$inventory_digest" \
      --argjson count "$inventory_count" \
      --argjson bytes "$inventory_bytes" '
        .schema == "shinrai.model-artifact-attestation.v1"
        and .model_id == $repository
        and .revision == $revision
        and .artifact_digest == $digest
        and .file_count == $count
        and .total_bytes == $bytes
      ' "$attestation" >/dev/null || die "snapshot attestation does not bind the inventory"
  fi
}

if [[ -e "$FINAL_DESTINATION" || -L "$FINAL_DESTINATION" ]]; then
  [[ -d "$FINAL_DESTINATION" && ! -L "$FINAL_DESTINATION" ]] || die "canonical destination is not a regular directory"
  verify_snapshot "$FINAL_DESTINATION" 1
  log "verified existing immutable snapshot: $FINAL_DESTINATION"
  exit 0
fi

[[ "$ACTION" == "stage" ]] || die "verified snapshot does not exist"
if [[ -e "$STAGE" || -L "$STAGE" ]]; then
  [[ -d "$STAGE" && ! -L "$STAGE" ]] || die "persistent stage path is unsafe"
else
  mkdir "$STAGE"
fi

quarantine_file() {
  local path="$1" suffix
  suffix="$(date -u +%Y%m%dT%H%M%SZ).$$"
  mv -- "$path" "$path.invalid.$suffix"
}

download_file() {
  local relative="$1" expected_size="$2" expected_sha="$3" target partial url
  target="$STAGE/$relative"
  partial="$target.part"
  mkdir -p "$(dirname "$target")"
  assert_plain_parents "$STAGE" "$relative" || die "stage contains a symlink for $relative"

  if verify_file "$STAGE" "$relative" "$expected_size" "$expected_sha"; then
    log "verified cached $relative"
    return 0
  fi
  if [[ -e "$target" || -L "$target" ]]; then
    [[ -f "$target" && ! -L "$target" ]] || die "unsafe staged artifact: $relative"
    quarantine_file "$target"
  fi
  if [[ -f "$partial" && ! -L "$partial" ]]; then
    if [[ "$(stat -c %s "$partial")" == "$expected_size" ]] \
      && [[ "$(sha256sum "$partial" | awk '{print $1}')" == "$expected_sha" ]]; then
      mv -- "$partial" "$target"
      return 0
    fi
    if (( $(stat -c %s "$partial") > expected_size )); then
      quarantine_file "$partial"
    fi
  elif [[ -e "$partial" || -L "$partial" ]]; then
    die "unsafe partial artifact: $relative"
  fi

  url="https://huggingface.co/${EXPECTED_REPOSITORY}/resolve/${EXPECTED_REVISION}/${relative}?download=true"
  log "downloading revision-pinned $relative via direct HTTPS fallback"
  if ! curl \
    --fail --location --show-error --silent \
    --proto '=https' --tlsv1.2 \
    --connect-timeout 30 --retry 8 --retry-delay 2 --retry-all-errors \
    --speed-limit 1024 --speed-time 300 \
    --continue-at - --output "$partial" "$url"; then
    # Some object-store redirects reject range resumption. Preserve the failed
    # partial for diagnosis, then retry once from byte zero without deleting it.
    if [[ -f "$partial" && ! -L "$partial" ]]; then quarantine_file "$partial"; fi
    curl \
      --fail --location --show-error --silent \
      --proto '=https' --tlsv1.2 \
      --connect-timeout 30 --retry 8 --retry-delay 2 --retry-all-errors \
      --speed-limit 1024 --speed-time 300 \
      --output "$partial" "$url"
  fi
  [[ -f "$partial" && ! -L "$partial" ]] || die "download did not create a regular file: $relative"
  [[ "$(stat -c %s "$partial")" == "$expected_size" ]] || die "downloaded size mismatch: $relative"
  [[ "$(sha256sum "$partial" | awk '{print $1}')" == "$expected_sha" ]] || die "downloaded SHA-256 mismatch: $relative"
  mv -- "$partial" "$target"
}

log "Hugging Face CLI bypassed: using the audited direct HTTPS fallback"
while IFS=$'\t' read -r relative size sha; do
  download_file "$relative" "$size" "$sha"
done <"$inventory_tsv"

verify_snapshot "$STAGE" 0
pack_sha="$(sha256sum "$PACK_MANIFEST" | awk '{print $1}')"
provenance_sha="$(sha256sum "$PROVENANCE" | awk '{print $1}')"
attestation_tmp="$STAGE/.shinrai-artifact.json.tmp.$$"
jq -n \
  --arg schema "shinrai.model-artifact-attestation.v1" \
  --arg model_id "$EXPECTED_REPOSITORY" \
  --arg revision "$EXPECTED_REVISION" \
  --arg artifact_digest "$inventory_digest" \
  --argjson file_count "$inventory_count" \
  --argjson total_bytes "$inventory_bytes" \
  --arg pack_manifest_sha256 "sha256:$pack_sha" \
  --arg provenance_sha256 "sha256:$provenance_sha" \
  --arg verified_at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --arg integrity_mode "$mode_hardening" \
  '{
    schema:$schema,
    model_id:$model_id,
    revision:$revision,
    artifact_digest:$artifact_digest,
    file_count:$file_count,
    total_bytes:$total_bytes,
    pack_manifest_sha256:$pack_manifest_sha256,
    provenance_sha256:$provenance_sha256,
    verified_at:$verified_at,
    download_mode:"revision_pinned_direct_https_fallback",
    integrity_mode:$integrity_mode
  }' >"$attestation_tmp"
mv -- "$attestation_tmp" "$STAGE/$EXPECTED_ATTESTATION"
verify_snapshot "$STAGE" 1

if [[ "$mode_hardening" == "filesystem_read_only" ]]; then
  chmod -R a-w "$STAGE" || die "native-filesystem read-only hardening failed"
else
  log "filesystem=$filesystem_type: skipping unsupported chmod; content hashes and evaluator :ro bind are mandatory"
fi

# Flush bytes before and directory metadata after the same-filesystem rename.
sync
[[ ! -e "$FINAL_DESTINATION" && ! -L "$FINAL_DESTINATION" ]] || die "destination appeared during staging"
mv -- "$STAGE" "$FINAL_DESTINATION"
sync
verify_snapshot "$FINAL_DESTINATION" 1
log "staged and attested $inventory_count files ($inventory_bytes bytes): $FINAL_DESTINATION"
