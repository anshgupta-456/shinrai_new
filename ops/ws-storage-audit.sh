#!/usr/bin/env bash
set -euo pipefail

REPO="${SHINRAI_WS_REPO:-$HOME/projects/shinrai-ws}"
CONTRACT="${SHRISTYVERSE_WS_LAYOUT:-$REPO/deploy/workstation/layout.v1.json}"

die() {
  echo "[ws-storage-audit] FAIL: $*" >&2
  exit 1
}

note() {
  echo "[ws-storage-audit] $*"
}

[[ "$(uname -s)" == Linux ]] || die "run this audit on the WS Linux environment"
[[ -r "$CONTRACT" ]] || die "missing layout contract: $CONTRACT"
command -v jq >/dev/null 2>&1 || die "jq is required"
command -v findmnt >/dev/null 2>&1 || die "findmnt is required"
jq -e '.schema == "shristyverse.ws-layout.v1"' "$CONTRACT" >/dev/null || die "unsupported layout contract schema"

registry_relative="$(jq -r '.project_registry' "$CONTRACT")"
REGISTRY="${SHRISTYVERSE_PROJECT_REGISTRY:-$REPO/$registry_relative}"
[[ -r "$REGISTRY" ]] || die "missing project registry: $REGISTRY"
jq -e '.schema == "shristyverse.project-registry.v1"' "$REGISTRY" >/dev/null || die "unsupported project registry schema"
jq -e '
  (.projects | length) > 0 and
  ([.projects[].id] | length == (unique | length)) and
  all(.projects[];
    (.id | test("^[a-z0-9][a-z0-9-]{1,62}$")) and
    (.source | startswith("/home/dev/projects/")) and
    (.products | type == "array") and
    ([.products[]] | length == (unique | length)) and
    all(.products[]; test("^[a-z0-9][a-z0-9-]{0,62}$"))
  )
' "$REGISTRY" >/dev/null || die "project registry contains duplicate or unsafe ids, sources, or products"

expected_machine="$(jq -r '.machine' "$CONTRACT")"
[[ "$(hostname)" == "$expected_machine" ]] || die "expected hostname $expected_machine, got $(hostname)"

source_root="$(jq -r '.linux.source_root' "$CONTRACT")"
source_fs="$(jq -r '.linux.required_filesystem' "$CONTRACT")"
warning_percent="$(jq -r '.linux.warning_percent' "$CONTRACT")"
critical_percent="$(jq -r '.linux.critical_percent' "$CONTRACT")"
[[ -d "$source_root" ]] || die "missing source root: $source_root"

actual_fs="$(findmnt -n -o FSTYPE -T "$source_root")"
[[ "$actual_fs" == "$source_fs" ]] || die "$source_root must use $source_fs, got $actual_fs"

root_use="$(df -P "$source_root" | awk 'NR == 2 {gsub(/%/, "", $5); print $5}')"
[[ "$root_use" =~ ^[0-9]+$ ]] || die "could not read Linux filesystem utilization"
if (( root_use >= critical_percent )); then
  die "Linux filesystem is ${root_use}% full (critical at ${critical_percent}%)"
elif (( root_use >= warning_percent )); then
  note "WARN Linux filesystem is ${root_use}% full (warning at ${warning_percent}%)"
else
  note "Linux filesystem utilization PASS: ${root_use}%"
fi

for key in c d e f; do
  mount="$(jq -r ".drives.${key}.mount" "$CONTRACT")"
  [[ -d "$mount" ]] || die "missing drive mount: $mount"
  drive_label="$(printf '%s' "$key" | tr '[:lower:]' '[:upper:]')"
  note "drive ${drive_label} mounted: $(df -hP "$mount" | awk 'NR == 2 {print $2 " total, " $4 " free, " $5 " used"}')"
done

canonical="$(jq -r '.projects[] | select(.id == "shinrai") | .source' "$REGISTRY")"
[[ -d "$canonical/.git" ]] || die "missing canonical Shinrai checkout: $canonical"

registered_sources=()
while IFS= read -r source; do
  [[ -n "$source" ]] && registered_sources+=("$source")
done < <(jq -r '.projects[].source' "$REGISTRY")

for source in "${registered_sources[@]}"; do
  [[ "$source" == "$source_root"/* ]] || die "registered source escapes source root: $source"
  [[ -d "$source" ]] || die "registered source checkout is absent: $source"
done

duplicate_shinrai=()
while IFS= read -r directory; do
  [[ -n "$directory" ]] && duplicate_shinrai+=("$directory")
done < <(find "$source_root" -mindepth 1 -maxdepth 1 -type d -name 'shinrai-*' ! -path "$canonical" -print | sort)
if (( ${#duplicate_shinrai[@]} > 0 )); then
  note "WARN superseded Shinrai checkouts remain:"
  printf '  %s\n' "${duplicate_shinrai[@]}"
else
  note "canonical Shinrai checkout uniqueness PASS"
fi

unregistered_sources=()
while IFS= read -r directory; do
  [[ -n "$directory" ]] || continue
  registered=false
  for source in "${registered_sources[@]}"; do
    if [[ "$directory" == "$source" ]]; then
      registered=true
      break
    fi
  done
  [[ "$registered" == true ]] || unregistered_sources+=("$directory")
done < <(find "$source_root" -mindepth 1 -maxdepth 1 -type d -print | sort)

if (( ${#unregistered_sources[@]} > 0 )); then
  note "WARN unregistered project checkouts remain:"
  printf '  %s\n' "${unregistered_sources[@]}"
else
  note "project registry coverage PASS"
fi

for forbidden_root in /mnt/d/projects /mnt/e/mac-share/projects; do
  if [[ -d "$forbidden_root" ]] && find "$forbidden_root" -mindepth 1 -maxdepth 1 -type d -print -quit | grep -q .; then
    note "WARN legacy source root still contains project directories: $forbidden_root"
  fi
done

if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  note "Docker utilization:"
  docker system df
else
  note "WARN Docker is not available to the current operator"
fi

bulk_project_root="$(jq -r '.drives.e.project_root' "$CONTRACT")"
operational_project_root="$(jq -r '.drives.f.project_root' "$CONTRACT")"
shared_directory="$(jq -r '.project_layout.shared_directory' "$CONTRACT")"
products_directory="$(jq -r '.project_layout.products_directory' "$CONTRACT")"

for root in "$bulk_project_root" "$operational_project_root"; do
  [[ -d "$root" ]] || die "provisioned project root is absent: $root"
done

while IFS= read -r project; do
  [[ -n "$project" ]] || continue
  bulk_root="$bulk_project_root/$project"
  ops_root="$operational_project_root/$project"
  build_root="$(jq -r '.drives.d.roots.build_cache' "$CONTRACT")/$project"
  download_root="$(jq -r '.drives.d.roots.download_cache' "$CONTRACT")/$project"
  for directory in "$bulk_root/$shared_directory" "$ops_root/$shared_directory" "$build_root" "$download_root"; do
    [[ -d "$directory" ]] || die "registered storage directory is absent: $directory"
  done

  manifest="$ops_root/layout.json"
  [[ -r "$manifest" ]] || die "missing project storage manifest: $manifest"
  jq -e --arg project "$project" --slurpfile registry "$REGISTRY" '
    .schema == "shristyverse.project-storage.v1" and
    .project == $project and
    .products == ($registry[0].projects[] | select(.id == $project) | .products)
  ' "$manifest" >/dev/null || die "project storage manifest does not match registry: $manifest"

  while IFS= read -r product; do
    [[ -n "$product" ]] || continue
    for directory in \
      "$bulk_root/$products_directory/$product" \
      "$ops_root/$products_directory/$product" \
      "$build_root/$product" \
      "$download_root/$product"; do
      [[ -d "$directory" ]] || die "registered product storage directory is absent: $directory"
    done
  done < <(jq -r --arg project "$project" '.projects[] | select(.id == $project) | .products[]' "$REGISTRY")
done < <(jq -r '.projects[].id' "$REGISTRY")

note "registered storage topology PASS"

note "audit complete"
