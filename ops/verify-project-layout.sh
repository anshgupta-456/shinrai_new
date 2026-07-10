#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PRODUCTS=(corporate education factory)
SURFACES=(FE BE AI Docs-Infra)

fail() {
  printf '[project-layout] FAIL: %s\n' "$*" >&2
  exit 1
}

check_path() {
  local path="$1"
  [[ -e "$path" ]] || fail "missing or broken path: ${path#"$ROOT"/}"
}

for product in "${PRODUCTS[@]}"; do
  root="$ROOT/products/$product"
  check_path "$root/product.json"
  check_path "$root/README.md"

  for surface in "${SURFACES[@]}"; do
    check_path "$root/$surface"
  done

  [[ -L "$root/FE" ]] || fail "$product/FE must be a symlink to the shared frontend"
  [[ -L "$root/BE" ]] || fail "$product/BE must be a symlink to the shared backend"
  check_path "$root/FE/package.json"
  check_path "$root/BE/package.json"

  python3 - "$root/product.json" "$product" <<'PY'
import json
import sys

path, expected = sys.argv[1:]
data = json.load(open(path, encoding="utf-8"))
if data.get("product") != expected:
    raise SystemExit(f"{path}: product must be {expected!r}")
if data.get("surfaces") != ["FE", "BE", "AI", "Docs-Infra"]:
    raise SystemExit(f"{path}: invalid surface contract")
PY

  for shared in agents gbrain ingest; do
    check_path "$root/AI/$shared"
  done
  for shared in platform-docs product-docs deploy ops; do
    check_path "$root/Docs-Infra/$shared"
  done
done

check_path "$ROOT/products/corporate/AI/meeting-asr"

for factory_path in cad-kernel vision factory-api compile render evaluation; do
  check_path "$ROOT/products/factory/AI/$factory_path"
done
check_path "$ROOT/products/factory/Docs-Infra/factory-deploy"

while IFS= read -r link; do
  target="$(python3 - "$link" <<'PY'
import os
import sys
print(os.path.realpath(sys.argv[1]))
PY
)"
  case "$target" in
    "$ROOT"/*) ;;
    *) fail "symlink escapes repository: ${link#"$ROOT"/} -> $target" ;;
  esac
done < <(find "$ROOT/products" -type l -print | sort)

printf '[project-layout] PASS: 3 products x 4 surfaces; all canonical targets resolve inside %s\n' "$ROOT"
