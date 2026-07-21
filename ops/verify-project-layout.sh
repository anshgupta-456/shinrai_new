#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
CORE_PRODUCTS=(Corporate Education)
SURFACES=(FE BE AI Infra Docs)

fail() {
  printf '[project-layout] FAIL: %s\n' "$*" >&2
  exit 1
}

check_path() {
  local path="$1"
  [[ -e "$path" ]] || fail "missing or broken path: ${path#"$ROOT"/}"
}

node "$ROOT/ops/agentic-chat-profiles.mjs" validate --root "$ROOT" >/dev/null || \
  fail "agentic chat profile registry is invalid"
node "$ROOT/ops/shinrai-design-editions.mjs" validate --root "$ROOT" >/dev/null || \
  fail "Shinrai Design edition registry is invalid"
node "$ROOT/ops/verify-shinrai-design-repositories.mjs" >/dev/null || \
  fail "Shinrai Design repository pins are invalid"
node "$ROOT/ops/verify-shinrai-capability-packs.mjs" >/dev/null || \
  fail "Shinrai capability pack registry is invalid"

for product in "${CORE_PRODUCTS[@]}"; do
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

factory_mode="$(git -C "$ROOT" ls-files -s projects/Factory | awk '{print $1}')"
[[ "$factory_mode" == "160000" ]] || fail "projects/Factory must be a git submodule"
grep -Fq 'path = projects/Factory' "$ROOT/.gitmodules" || fail "Factory submodule path is missing"
grep -Fq 'url = https://github.com/nexu-io/open-design' "$ROOT/.gitmodules" || fail "Factory upstream is not Open Design"

for path in \
  "$ROOT/deploy/factory-open-design/docker-compose.yml" \
  "$ROOT/deploy/factory-open-design/Caddyfile" \
  "$ROOT/deploy/factory-open-design/patches/0002-factory-mail-intake.patch" \
  "$ROOT/deploy/factory-open-design/patches/0003-factory-routing-catalog.patch" \
  "$ROOT/deploy/factory-open-design/patches/0004-factory-routing-refresh.patch" \
  "$ROOT/deploy/factory-open-design/mail-intake/Dockerfile" \
  "$ROOT/deploy/factory-open-design/mail-intake/mail_intake.py" \
  "$ROOT/deploy/factory-open-design/mail-intake/server.py" \
  "$ROOT/deploy/factory-open-design/tests/test_mail_intake.py" \
  "$ROOT/deploy/factory-open-design/knowledge-vault/context.jsonld" \
  "$ROOT/deploy/factory-open-design/knowledge-vault/README.md" \
  "$ROOT/deploy/factory-open-design/knowledge-vault/shinrai_knowledge_vault.py" \
  "$ROOT/deploy/factory-open-design/tests/test_knowledge_vault.py" \
  "$ROOT/ops/ws-factory-open-design-backup.sh" \
  "$ROOT/ops/ws-factory-open-design-restore-drill.sh" \
  "$ROOT/ops/ws-factory-cad-artifact-key.sh" \
  "$ROOT/ops/lib/verify-factory-cad-backup.mjs" \
  "$ROOT/ops/lib/shinrai-design-candidate-backup-contract.sh" \
  "$ROOT/ops/ws-shinrai-design-candidate-backup.sh" \
  "$ROOT/ops/ws-shinrai-design-candidate-restore-drill.sh" \
  "$ROOT/ops/ws-factory-open-design-deploy.sh" \
  "$ROOT/docs/SHINRAI-DESIGN-BACKUP-RESTORE.md" \
  "$ROOT/docs/FACTORY-PHASE-1-RESET.md"; do
  check_path "$path"
done

for retired in \
  "$ROOT/projects/shinrai/factory" \
  "$ROOT/ops/ws-factory-mfg-smoke.sh" \
  "$ROOT/ops/ws-qwen9b-live-test.sh"; do
  [[ ! -e "$retired" && ! -L "$retired" ]] || \
    fail "retired Factory path still exists: ${retired#"$ROOT"/}"
done

for path in \
  "$ROOT/products/factory/product.json" \
  "$ROOT/products/factory/FE/README.md" \
  "$ROOT/products/factory/BE/README.md" \
  "$ROOT/products/factory/AI/README.md" \
  "$ROOT/products/factory/Docs-Infra/README.md"; do
  check_path "$path"
done

legacy_factory_ref_patterns=(
  'ws-factory-mfg-smoke\.sh'
  'ws-qwen9b-live-test\.sh'
  'projects/shinrai/factory/'
  '(^|[^[:alnum:]_])8420([^[:alnum:]_]|$)'
)

for pattern in "${legacy_factory_ref_patterns[@]}"; do
  if matches="$(
    git -C "$ROOT" grep -n -E "$pattern" -- ops deploy \
      ':(exclude)ops/verify-project-layout.sh'
  )"; then
    fail "retired Factory infrastructure reference remains:
$matches"
  else
    grep_status=$?
    [[ "$grep_status" -eq 1 ]] || fail "could not scan for retired Factory infrastructure references"
  fi
done

bash "$ROOT/ops/verify-shinrai-ownership.sh"
printf '[project-layout] PASS: Shinrai Design Corporate/Education/Factory edition ownership surfaces\n'
