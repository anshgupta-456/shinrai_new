#!/usr/bin/env bash
# Stage the exact allowlisted Unlimited-OCR evaluation snapshot on the WS.
set -euo pipefail

umask 077

EXPECTED_REPOSITORY="baidu/Unlimited-OCR"
EXPECTED_REVISION="2a06ebf2d6f600f95fd2b99f6ccdee18a52e3b8f"
EXPECTED_DESTINATION="/mnt/d/models/unlimited-ocr/2026-07-21/${EXPECTED_REVISION}"
EXPECTED_ATTESTATION=".shinrai-artifact.json"
EXPECTED_DIGEST="sha256:df50435345a968e4603a579aac9a1e2fd7a25d98f6c06f6b83a2c814597d308a"
EXPECTED_FILE_COUNT=8
EXPECTED_TOTAL_BYTES=6682955422
PACK_RELATIVE="projects/Shinrai-Capabilities/packs/document-ocr-eval"

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
PACK_ROOT="$REPO/$PACK_RELATIVE"
PACK_MANIFEST="$PACK_ROOT/pack.yaml"
PROVENANCE="$PACK_ROOT/legal/model-provenance.json"
FINAL_DESTINATION="$EXPECTED_DESTINATION"

if [[ "${SHINRAI_UNLIMITED_OCR_TEST_MODE:-0}" == "1" ]]; then
  REPO="${SHINRAI_UNLIMITED_OCR_TEST_REPO:?test repository is required}"
  PACK_ROOT="$REPO/$PACK_RELATIVE"
  PACK_MANIFEST="$PACK_ROOT/pack.yaml"
  PROVENANCE="$PACK_ROOT/legal/model-provenance.json"
  FINAL_DESTINATION="${SHINRAI_UNLIMITED_OCR_TEST_DESTINATION:?test destination is required}"
  EXPECTED_DIGEST="${SHINRAI_UNLIMITED_OCR_TEST_EXPECTED_DIGEST:?test artifact digest is required}"
  EXPECTED_FILE_COUNT="${SHINRAI_UNLIMITED_OCR_TEST_EXPECTED_FILE_COUNT:?test file count is required}"
  EXPECTED_TOTAL_BYTES="${SHINRAI_UNLIMITED_OCR_TEST_EXPECTED_TOTAL_BYTES:?test byte count is required}"
fi

PARENT="$(dirname "$FINAL_DESTINATION")"
STAGE="$PARENT/.${EXPECTED_REVISION}.stage"
QUARANTINE="$PARENT/.${EXPECTED_REVISION}.invalid"
LOCK_FILE="$PARENT/.unlimited-ocr-stage.lock"
ACTION="${1:-stage}"

log() { printf '[unlimited-ocr-stage] %s\n' "$*"; }
die() { printf '[unlimited-ocr-stage] ERROR: %s\n' "$*" >&2; exit 1; }

for command in cmp curl flock jq sha256sum stat sync; do
  command -v "$command" >/dev/null 2>&1 || die "$command is required"
done
[[ "$ACTION" == "stage" || "$ACTION" == "verify" ]] || die "usage: $0 {stage|verify}"
[[ -f "$PACK_MANIFEST" && ! -L "$PACK_MANIFEST" ]] || die "missing regular pack manifest"
[[ -f "$PROVENANCE" && ! -L "$PROVENANCE" ]] || die "missing regular model provenance"

repository="$(jq -er '.model_contract.repository' "$PACK_MANIFEST")"
revision="$(jq -er '.model_contract.revision' "$PACK_MANIFEST")"
contract_path="$(jq -er '.model_contract.path' "$PACK_MANIFEST")"
contract_digest="$(jq -er '.model_contract.digest' "$PACK_MANIFEST")"
contract_count="$(jq -er '.model_contract.file_count' "$PACK_MANIFEST")"
contract_bytes="$(jq -er '.model_contract.total_bytes' "$PACK_MANIFEST")"
contract_attestation="$(jq -er '.model_contract.attestation_file' "$PACK_MANIFEST")"

[[ "$repository" == "$EXPECTED_REPOSITORY" ]] || die "pack model repository is not approved"
[[ "$revision" == "$EXPECTED_REVISION" ]] || die "pack model revision is not approved"
[[ "$contract_path" == "$EXPECTED_DESTINATION" ]] || die "pack model path is not the canonical WS destination"
[[ "$contract_digest" == "$EXPECTED_DIGEST" ]] || die "pack artifact digest is not approved"
[[ "$contract_count" == "$EXPECTED_FILE_COUNT" && "$contract_bytes" == "$EXPECTED_TOTAL_BYTES" ]] || die "pack artifact inventory totals drifted"
[[ "$contract_attestation" == "$EXPECTED_ATTESTATION" ]] || die "pack attestation filename is not approved"

jq -e --arg repository "$EXPECTED_REPOSITORY" --arg revision "$EXPECTED_REVISION" --arg digest "$EXPECTED_DIGEST" \
  --argjson count "$EXPECTED_FILE_COUNT" --argjson bytes "$EXPECTED_TOTAL_BYTES" '
  .schema == "shinrai.document-ocr-eval.model-provenance.v1"
  and .model.repository == $repository
  and .model.revision == $revision
  and .snapshot.manifest_digest == $digest
  and .snapshot.file_count == $count
  and .snapshot.total_bytes == $bytes
  and ((.snapshot.files | type) == "array" and (.snapshot.files | length) == $count)
  and all(.snapshot.files[];
    ((.path | type) == "string" and (.path | test("^[A-Za-z0-9._-]+$")))
    and ((.size | type) == "number" and .size >= 0 and (.size | floor) == .size)
    and ((.sha256 | type) == "string" and (.sha256 | test("^[0-9a-f]{64}$"))))
  and all(.snapshot.files[]; (.path | test("\\.(py|pyc|whl|pdf)$"; "i") | not))
' "$PROVENANCE" >/dev/null || die "model provenance contract is invalid"
[[ "$(jq '[.snapshot.files[].path] | length == (unique | length)' "$PROVENANCE")" == "true" ]] \
  || die "provenance inventory contains duplicate paths"
[[ "$(jq '[.snapshot.files[].size] | add' "$PROVENANCE")" == "$contract_bytes" ]] \
  || die "provenance byte count differs from its inventory"

canonical="$(LC_ALL=C jq -cS --arg model_id "$EXPECTED_REPOSITORY" --arg revision "$EXPECTED_REVISION" \
  '{files:(.snapshot.files | sort_by(.path)),model_id:$model_id,revision:$revision}' "$PROVENANCE")"
computed="sha256:$(printf '%s' "$canonical" | sha256sum | awk '{print $1}')"
[[ "$computed" == "$EXPECTED_DIGEST" ]] || die "canonical inventory digest mismatch"

inventory="$(mktemp "${TMPDIR:-/tmp}/unlimited-ocr-inventory.XXXXXX")"
expected_names="$(mktemp "${TMPDIR:-/tmp}/unlimited-ocr-names.XXXXXX")"
actual_names="$(mktemp "${TMPDIR:-/tmp}/unlimited-ocr-actual.XXXXXX")"
cleanup_temp() { rm -f -- "$inventory" "$expected_names" "$actual_names"; }
trap cleanup_temp EXIT
LC_ALL=C jq -r '.snapshot.files | sort_by(.path)[] | [.path, (.size | tostring), .sha256] | @tsv' \
  "$PROVENANCE" >"$inventory"
cut -f1 "$inventory" >"$expected_names"

verify_file() {
  local root="$1" relative="$2" expected_size="$3" expected_sha="$4" path
  path="$root/$relative"
  [[ -f "$path" && ! -L "$path" ]] || return 1
  [[ "$(stat -c %h "$path")" == "1" ]] || return 1
  [[ "$(stat -c %s "$path")" == "$expected_size" ]] || return 1
  [[ "$(sha256sum "$path" | awk '{print $1}')" == "$expected_sha" ]]
}

verify_snapshot() {
  local root="$1" require_attestation="${2:-1}" relative size sha attestation path name
  [[ -d "$root" && ! -L "$root" ]] || die "snapshot is missing or unsafe: $root"
  while IFS=$'\t' read -r relative size sha; do
    verify_file "$root" "$relative" "$size" "$sha" || die "artifact verification failed: $relative"
  done <"$inventory"
  : >"$actual_names"
  for path in "$root"/* "$root"/.[!.]* "$root"/..?*; do
    [[ -e "$path" || -L "$path" ]] || continue
    [[ -f "$path" && ! -L "$path" ]] || die "snapshot contains a non-regular root entry"
    name="${path##*/}"
    [[ "$name" == "$EXPECTED_ATTESTATION" ]] || printf '%s\n' "$name" >>"$actual_names"
  done
  LC_ALL=C sort -o "$actual_names" "$actual_names"
  cmp -s "$expected_names" "$actual_names" || die "snapshot root inventory differs from the allowlist"
  if [[ "$require_attestation" == "1" ]]; then
    attestation="$root/$EXPECTED_ATTESTATION"
    [[ -f "$attestation" && ! -L "$attestation" && "$(stat -c %h "$attestation")" == "1" ]] \
      || die "snapshot attestation is missing or unsafe"
    jq -e --arg repository "$EXPECTED_REPOSITORY" --arg revision "$EXPECTED_REVISION" --arg digest "$EXPECTED_DIGEST" \
      --argjson count "$EXPECTED_FILE_COUNT" --argjson bytes "$EXPECTED_TOTAL_BYTES" '
      .schema == "shinrai.model-artifact-attestation.v1"
      and .model_id == $repository
      and .revision == $revision
      and .artifact_digest == $digest
      and .file_count == $count
      and .total_bytes == $bytes
    ' "$attestation" >/dev/null || die "snapshot attestation does not bind the inventory"
  fi
}

mkdir -p "$PARENT"
[[ -d "$PARENT" && ! -L "$PARENT" ]] || die "model parent is missing or is a symlink"
exec 9>"$LOCK_FILE"
flock -w 120 9 || die "another Unlimited-OCR staging operation owns the lock"

filesystem_type="$(stat -f -c %T "$PARENT")"
case "$filesystem_type" in
  9p|v9fs|drvfs|fuseblk) mode_hardening="content_attested_ro_bind_required" ;;
  *) mode_hardening="filesystem_read_only" ;;
esac

if [[ -e "$FINAL_DESTINATION" || -L "$FINAL_DESTINATION" ]]; then
  [[ -d "$FINAL_DESTINATION" && ! -L "$FINAL_DESTINATION" ]] || die "canonical destination is unsafe"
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
  local path="$1" name
  if [[ -e "$QUARANTINE" || -L "$QUARANTINE" ]]; then
    [[ -d "$QUARANTINE" && ! -L "$QUARANTINE" ]] || die "artifact quarantine is unsafe"
  else
    mkdir "$QUARANTINE"
  fi
  name="${path##*/}"
  mv -- "$path" "$QUARANTINE/$name.$(date -u +%Y%m%dT%H%M%SZ).$$"
}

download_file() {
  local relative="$1" expected_size="$2" expected_sha="$3" target partial url
  target="$STAGE/$relative"
  partial="$target.part"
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
    if (( $(stat -c %s "$partial") > expected_size )); then quarantine_file "$partial"; fi
  elif [[ -e "$partial" || -L "$partial" ]]; then
    die "unsafe partial artifact: $relative"
  fi
  url="https://huggingface.co/${EXPECTED_REPOSITORY}/resolve/${EXPECTED_REVISION}/${relative}?download=true"
  log "downloading revision-pinned $relative"
  if ! curl --fail --location --show-error --silent --proto '=https' --tlsv1.2 \
    --connect-timeout 30 --retry 8 --retry-delay 2 --retry-all-errors \
    --speed-limit 1024 --speed-time 300 --continue-at - --output "$partial" "$url"; then
    if [[ -f "$partial" && ! -L "$partial" ]]; then quarantine_file "$partial"; fi
    curl --fail --location --show-error --silent --proto '=https' --tlsv1.2 \
      --connect-timeout 30 --retry 8 --retry-delay 2 --retry-all-errors \
      --speed-limit 1024 --speed-time 300 --output "$partial" "$url"
  fi
  [[ -f "$partial" && ! -L "$partial" ]] || die "download did not create a regular file: $relative"
  [[ "$(stat -c %s "$partial")" == "$expected_size" ]] || die "downloaded size mismatch: $relative"
  [[ "$(sha256sum "$partial" | awk '{print $1}')" == "$expected_sha" ]] || die "downloaded SHA-256 mismatch: $relative"
  mv -- "$partial" "$target"
}

while IFS=$'\t' read -r relative size sha; do
  download_file "$relative" "$size" "$sha"
done <"$inventory"
verify_snapshot "$STAGE" 0

pack_sha="$(sha256sum "$PACK_MANIFEST" | awk '{print $1}')"
provenance_sha="$(sha256sum "$PROVENANCE" | awk '{print $1}')"
attestation_tmp="$STAGE/.shinrai-artifact.json.tmp.$$"
jq -n \
  --arg model_id "$EXPECTED_REPOSITORY" \
  --arg revision "$EXPECTED_REVISION" \
  --arg artifact_digest "$EXPECTED_DIGEST" \
  --arg pack_manifest_sha256 "sha256:$pack_sha" \
  --arg provenance_sha256 "sha256:$provenance_sha" \
  --arg verified_at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --arg integrity_mode "$mode_hardening" \
  --argjson file_count "$EXPECTED_FILE_COUNT" \
  --argjson total_bytes "$EXPECTED_TOTAL_BYTES" '
    {schema:"shinrai.model-artifact-attestation.v1",model_id:$model_id,revision:$revision,
     artifact_digest:$artifact_digest,file_count:$file_count,total_bytes:$total_bytes,
     pack_manifest_sha256:$pack_manifest_sha256,provenance_sha256:$provenance_sha256,
     verified_at:$verified_at,download_mode:"revision_pinned_direct_https",integrity_mode:$integrity_mode}
  ' >"$attestation_tmp"
mv -- "$attestation_tmp" "$STAGE/$EXPECTED_ATTESTATION"
verify_snapshot "$STAGE" 1

if [[ "$mode_hardening" == "filesystem_read_only" ]]; then
  chmod -R a-w "$STAGE" || die "native-filesystem read-only hardening failed"
else
  log "filesystem=$filesystem_type: evaluator read-only bind and content attestation are mandatory"
fi
sync
[[ ! -e "$FINAL_DESTINATION" && ! -L "$FINAL_DESTINATION" ]] || die "destination appeared during staging"
mv -- "$STAGE" "$FINAL_DESTINATION"
sync
verify_snapshot "$FINAL_DESTINATION" 1
log "staged and attested $EXPECTED_FILE_COUNT files ($EXPECTED_TOTAL_BYTES bytes): $FINAL_DESTINATION"
