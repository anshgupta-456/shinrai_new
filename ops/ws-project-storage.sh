#!/usr/bin/env bash
set -euo pipefail

usage() {
  echo "usage: $0 plan|apply <project-slug>" >&2
  exit 64
}

[[ $# == 2 ]] || usage
mode="$1"
slug="$2"
[[ "$mode" == plan || "$mode" == apply ]] || usage
[[ "$slug" =~ ^[a-z0-9][a-z0-9-]{1,62}$ ]] || {
  echo "project slug must be 2-63 lowercase letters, digits, or hyphens" >&2
  exit 64
}

REPO="${SHINRAI_WS_REPO:-$HOME/projects/shinrai-ws}"
CONTRACT="${SHRISTYVERSE_WS_LAYOUT:-$REPO/deploy/workstation/layout.v1.json}"
[[ -r "$CONTRACT" ]] || {
  echo "missing layout contract: $CONTRACT" >&2
  exit 66
}
command -v jq >/dev/null 2>&1 || {
  echo "jq is required" >&2
  exit 69
}
jq -e '.schema == "shristyverse.ws-layout.v1"' "$CONTRACT" >/dev/null || {
  echo "unsupported layout contract schema" >&2
  exit 65
}

registry_relative="$(jq -r '.project_registry' "$CONTRACT")"
REGISTRY="${SHRISTYVERSE_PROJECT_REGISTRY:-$REPO/$registry_relative}"
[[ -r "$REGISTRY" ]] || {
  echo "missing project registry: $REGISTRY" >&2
  exit 66
}
jq -e '.schema == "shristyverse.project-registry.v1"' "$REGISTRY" >/dev/null || {
  echo "unsupported project registry schema" >&2
  exit 65
}

project_count="$(jq --arg slug "$slug" '[.projects[] | select(.id == $slug)] | length' "$REGISTRY")"
[[ "$project_count" == 1 ]] || {
  echo "project must be registered exactly once: $slug" >&2
  exit 65
}

bulk_root="$(jq -r '.drives.e.project_root' "$CONTRACT")/$slug"
ops_root="$(jq -r '.drives.f.project_root' "$CONTRACT")/$slug"
build_root="$(jq -r '.drives.d.roots.build_cache' "$CONTRACT")/$slug"
download_root="$(jq -r '.drives.d.roots.download_cache' "$CONTRACT")/$slug"

bulk_children=()
while IFS= read -r child; do
  bulk_children+=("$child")
done < <(jq -r '.project_layout.bulk[]' "$CONTRACT")

operational_children=()
while IFS= read -r child; do
  operational_children+=("$child")
done < <(jq -r '.project_layout.operational[]' "$CONTRACT")

shared_directory="$(jq -r '.project_layout.shared_directory' "$CONTRACT")"
products_directory="$(jq -r '.project_layout.products_directory' "$CONTRACT")"

for segment in "$shared_directory" "$products_directory" "${bulk_children[@]}" "${operational_children[@]}"; do
  [[ "$segment" =~ ^[a-z0-9][a-z0-9-]{0,62}$ ]] || {
    echo "unsafe directory segment in layout contract: $segment" >&2
    exit 65
  }
done
bulk_shared="$bulk_root/$shared_directory"
ops_shared="$ops_root/$shared_directory"

directories=("$bulk_root" "$ops_root" "$build_root" "$download_root" "$bulk_shared" "$ops_shared")
for child in "${bulk_children[@]}"; do directories+=("$bulk_shared/$child"); done
for child in "${operational_children[@]}"; do directories+=("$ops_shared/$child"); done

while IFS= read -r product; do
  [[ -n "$product" ]] || continue
  [[ "$product" =~ ^[a-z0-9][a-z0-9-]{0,62}$ ]] || {
    echo "unsafe product id in registry: $product" >&2
    exit 65
  }
  bulk_product="$bulk_root/$products_directory/$product"
  ops_product="$ops_root/$products_directory/$product"
  directories+=("$bulk_product" "$ops_product" "$build_root/$product" "$download_root/$product")
  for child in "${bulk_children[@]}"; do directories+=("$bulk_product/$child"); done
  for child in "${operational_children[@]}"; do directories+=("$ops_product/$child"); done
done < <(jq -r --arg slug "$slug" '.projects[] | select(.id == $slug) | .products[]' "$REGISTRY")

echo "[ws-project-storage] project=$slug mode=$mode"
printf '[ws-project-storage] %s\n' "${directories[@]}"

if [[ "$mode" == plan ]]; then
  echo "[ws-project-storage] no changes made"
  exit 0
fi

umask 027

for drive in /mnt/d /mnt/e /mnt/f; do
  [[ -d "$drive" && -w "$drive" ]] || {
    echo "required drive is not writable: $drive" >&2
    exit 73
  }
done

posix_modes=true
for directory in "${directories[@]}"; do
  mkdir -p -- "$directory"
  if [[ "$posix_modes" == true ]] && ! chmod 0750 -- "$directory" 2>/dev/null; then
    posix_modes=false
    echo "[ws-project-storage] WARN POSIX mode changes are unavailable on this DrvFs mount; enforce Windows ACLs and product-scoped service mounts" >&2
  fi
done

manifest="$ops_root/layout.json"
temporary="$(mktemp "$ops_root/.layout.XXXXXXXX")"
jq -n \
  --arg schema "shristyverse.project-storage.v1" \
  --arg project "$slug" \
  --arg bulk_root "$bulk_root" \
  --arg operational_root "$ops_root" \
  --arg build_root "$build_root" \
  --arg download_root "$download_root" \
  --argjson products "$(jq -c --arg slug "$slug" '.projects[] | select(.id == $slug) | .products' "$REGISTRY")" \
  --arg created_at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  '{schema:$schema,project:$project,products:$products,bulk_root:$bulk_root,operational_root:$operational_root,build_root:$build_root,download_root:$download_root,created_at:$created_at}' \
  >"$temporary"
chmod 0640 "$temporary" 2>/dev/null || true
mv -f -- "$temporary" "$manifest"
echo "[ws-project-storage] provisioned $slug"
