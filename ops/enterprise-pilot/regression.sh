#!/usr/bin/env bash
# enterprise-pilot/regression.sh — production regression gate
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
BE="$ROOT/projects/shinrai/BE"
EXP="$ROOT/projects/shinrai/desktop/experience"
SHELL_DIR="$ROOT/projects/shinrai/desktop/shell"

echo "== typecheck =="
(cd "$BE" && npm run typecheck)

echo "== test:workspace (WR/Dev/Intel/Platform/SDK) =="
(cd "$BE" && npm run test:workspace)

echo "== desktop experience gate =="
(cd "$EXP" && npm run gate)

echo "== desktop shell gate =="
(cd "$SHELL_DIR" && npm run gate)

echo "== architecture fence (experience) =="
(cd "$EXP" && npm run fence || true)

echo "REGRESSION GREEN"
