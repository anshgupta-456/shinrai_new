#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"

fail() {
  printf '[shinrai-ownership] FAIL: %s\n' "$*" >&2
  exit 1
}

python3 - "$ROOT" <<'PY'
import json
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
expected = ["FE", "BE", "AI", "Docs-Infra"]
for product in ("corporate", "education", "factory"):
    product_root = root / "products" / product
    manifest = json.loads((product_root / "product.json").read_text(encoding="utf-8"))
    if manifest.get("product") != product:
        raise SystemExit(f"{product}: invalid product key")
    if manifest.get("surfaces") != expected:
        raise SystemExit(f"{product}: surfaces must be {expected!r}")
    for surface in expected:
        if not (product_root / surface).exists():
            raise SystemExit(f"{product}: missing {surface}")
PY

for retired in \
  ops/ws-qwopus-fastlane.sh \
  ops/ws-qwen9b-vision.sh \
  ops/ws-qwen9b-models-stage.sh \
  ops/ws-north-mini-code.sh \
  ops/coder.sh; do
  [[ ! -e "$ROOT/$retired" ]] || fail "retired launcher exists: $retired"
done

for required in \
  docs/SHINRAI-OWNERSHIP-ARCHITECTURE.md \
  docs/CODEBASE-CLEANUP-LEDGER.md \
  ops/shinrai-code.sh; do
  [[ -f "$ROOT/$required" ]] || fail "missing ownership artifact: $required"
done

if matches="$(
  awk '/^\+[^+]/ { sub(/^\+/, ""); if ($0 !~ /SHINRAI_FACTORY_EDITION/ && $0 !~ /VELA_LINK_URL/) print }' \
    "$ROOT"/deploy/factory-open-design/patches/*.patch |
    grep -Ein 'contribute to open-design|https?://[^ ]*open-design|loading open design|popup blocked.*open design' || true
)"; [[ -n "$matches" ]]; then
  fail "vendor branding is present in added Factory-edition UI copy:\n$matches"
fi

if matches="$(
  git -C "$ROOT" grep -n -E 'ws-(qwopus-fastlane|qwen9b-(vision|models-stage)|north-mini-code)\.sh' -- \
    ops deploy ':(exclude)ops/verify-shinrai-ownership.sh' ':(exclude)ops/tests/**' || true
)"; [[ -n "$matches" ]]; then
  fail "retired model launcher reference remains:\n$matches"
fi

printf '[shinrai-ownership] PASS: product facets, model retirement, and Factory visible-branding contract\n'
