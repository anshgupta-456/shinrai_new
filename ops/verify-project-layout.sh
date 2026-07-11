#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PRODUCTS=(Corporate Factory Education)
SURFACES=(FE BE AI Infra Docs)

fail() {
  printf '[project-layout] FAIL: %s\n' "$*" >&2
  exit 1
}

check_path() {
  local path="$1"
  [[ -e "$path" ]] || fail "missing or broken path: ${path#"$ROOT"/}"
}

for product in "${PRODUCTS[@]}"; do
  root="$ROOT/projects/$product"
  check_path "$root/product.json"
  check_path "$root/README.md"

  for surface in "${SURFACES[@]}"; do
    check_path "$root/$surface"
  done

  check_path "$root/FE/source/package.json"
  check_path "$root/BE/source/package.json"
  check_path "$root/AI/source"
  check_path "$root/Infra/source"
  check_path "$root/Docs/source"
  [[ -L "$root/FE/source" ]] || fail "$product/FE/source must be a symlink"
  [[ -L "$root/BE/source" ]] || fail "$product/BE/source must be a symlink"

  expected_product="$(printf '%s' "$product" | tr '[:upper:]' '[:lower:]')"
  python3 - "$root/product.json" "$expected_product" <<'PY'
import json
import sys

path, expected = sys.argv[1:]
data = json.load(open(path, encoding="utf-8"))
if data.get("product") != expected:
    raise SystemExit(f"{path}: product must be {expected!r}")
if data.get("surfaces") != ["FE", "BE", "AI", "Infra", "Docs"]:
    raise SystemExit(f"{path}: invalid surface contract")
PY
done

for link in \
  "$ROOT/projects/Corporate/FE/source" "$ROOT/projects/Corporate/BE/source" \
  "$ROOT/projects/Corporate/AI/source" "$ROOT/projects/Corporate/Infra/source" \
  "$ROOT/projects/Corporate/Docs/source" \
  "$ROOT/projects/Factory/FE/source" "$ROOT/projects/Factory/BE/source" \
  "$ROOT/projects/Factory/AI/source" "$ROOT/projects/Factory/Infra/source" \
  "$ROOT/projects/Factory/Docs/source" \
  "$ROOT/projects/Education/FE/source" "$ROOT/projects/Education/BE/source" \
  "$ROOT/projects/Education/AI/source" "$ROOT/projects/Education/Infra/source" \
  "$ROOT/projects/Education/Docs/source"; do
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
done

printf '[project-layout] PASS: 3 products x 5 surfaces; all canonical targets resolve inside %s\n' "$ROOT"
