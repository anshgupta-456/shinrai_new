#!/usr/bin/env bash
# shinrai-box-tests.sh - run SHINRAI's test suites on the GPU box, not on the laptop.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# The laptop has 7.4 GB of RAM and runs the whole stack; the full suites there competed with it (2026-11-25: two
# Core tests failed under memory pressure and passed on the box). This copies CODE ONLY - never .env* (secrets),
# never .dev-data / databases / blobs / venvs (data stays on the laptop) - to ~/temp_data/shinrai-check on the box,
# in the repo's own layout because tests read files across it, and runs a command there.
#   bash ops/shinrai-box-tests.sh sync            copy the code (first time: then run 'npm ci')
#   bash ops/shinrai-box-tests.sh run '<cmd>'     run <cmd> in ~/temp_data/shinrai-check/projects/shinrai
# e.g. run 'cd BE && node --experimental-strip-types --test tests/unit/*.test.mts'
#      run 'cd ../.. && node --test ops/tests/bringup-automation.test.mjs'
# Box: SHINRAI_MODEL_HOST (default saveenas@192.168.30.206).
set -euo pipefail
BOX="${SHINRAI_MODEL_HOST:-saveenas@192.168.30.206}"
ROOT='~/temp_data/shinrai-check'
APP="$ROOT/projects/shinrai"
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
P=projects/shinrai

case "${1:-}" in
sync)
    # One-time move from the old flat layout: keep the installed node_modules.
    ssh -o BatchMode=yes "$BOX" "mkdir -p $APP && if [ -d $ROOT/node_modules ] && [ ! -d $APP/node_modules ]; then mv $ROOT/node_modules $APP/ && rm -rf $ROOT/BE $ROOT/frontend $ROOT/shared $ROOT/moat $ROOT/events $ROOT/desktop $ROOT/brain $ROOT/extension $ROOT/package.json $ROOT/package-lock.json $ROOT/tsconfig*.json; fi; \
        cd $APP && for d in BE frontend; do [ -d \$d/node_modules ] && mv \$d/node_modules /tmp/nm-\$d-\$\$ ; done; \
        rm -rf BE frontend shared moat events desktop brain extension agents $ROOT/ops; \
        mkdir -p BE frontend; for d in BE frontend; do [ -d /tmp/nm-\$d-\$\$ ] && mv /tmp/nm-\$d-\$\$ \$d/node_modules; done; true"
    # Code only: no node_modules or build output, no .env* (secrets), no .dev-data / databases / blobs / venvs (data stays here).
    tar -czf - -C "$REPO" \
        --exclude='node_modules' --exclude='.next' --exclude='.dev-data' --exclude='.env' --exclude='.env.*' \
        --exclude='*.db' --exclude='*.db-wal' --exclude='*.db-shm' --exclude='*.sqlite' --exclude='__pycache__' \
        --exclude='.venv' --exclude='dist' --exclude='out' --exclude='release' --exclude='data' \
        ops SHINRAI-START.cmd $P/agents/runtime $P/package.json $P/package-lock.json $P/tsconfig.base.json $P/tsconfig.json \
        $P/BE $P/frontend $P/shared $P/moat $P/events $P/desktop $P/brain $P/extension $P/agents/shinrai $P/agents/shinrai_read \
        | ssh -o BatchMode=yes "$BOX" "tar -xzf - -C $ROOT && find $ROOT -name '.env*' -not -name '.env.example' -not -path '*/node_modules/*' | head -3"
    # Hermes and its Python environment already live on the box (the rollback runtime's own copy): tests that mint
    # through it (moat-loop) use it read-only through a link. Removing the link on the next sync never touches it.
    ssh -o BatchMode=yes "$BOX" "[ -d ~/temp_data/src/projects/shinrai/agents/hermes/.venv ] && ln -sfn ~/temp_data/src/projects/shinrai/agents/hermes $APP/agents/hermes; true"
    echo "synced"
    ;;
run)
    shift
    ssh -o BatchMode=yes "$BOX" "cd $APP && $*"
    ;;
*)
    echo "usage: shinrai-box-tests.sh sync | run '<cmd>'" >&2
    exit 2
    ;;
esac
