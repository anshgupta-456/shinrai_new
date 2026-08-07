#!/usr/bin/env bash
# enterprise-pilot/security.sh — security smokes for enterprise pilot
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
BE="$ROOT/projects/shinrai/BE"

echo "== Product WS absence (env scan) =="
if git -C "$ROOT" grep -n "shristyverse-win" -- "projects/shinrai/BE/.env" "deploy/product/.env" 2>/dev/null; then
  echo "FAIL: Product WS reference in env" >&2
  exit 1
fi
echo "OK: no Product WS env hit (or env untracked)"

echo "== separation =="
(cd "$BE" && npm run test:separation)

echo "== moat-loop =="
(cd "$BE" && npm run test:moat-loop)

echo "== workspace fences (includes isolation) =="
(cd "$BE" && npm run test:workspace)

echo "SECURITY GATE GREEN"
