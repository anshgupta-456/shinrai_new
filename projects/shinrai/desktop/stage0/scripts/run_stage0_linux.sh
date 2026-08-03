#!/usr/bin/env bash
# Stage 0 platform spike — linux / H200 (NO SUDO).
#
# Usage (after the stage0 tree exists on the box):
#   cd /path/to/shinrai/.../projects/shinrai/desktop/stage0
#   bash scripts/run_stage0_linux.sh
#
# Does NOT call apt/sudo. Uses conda/venv python + npm user installs.
# Missing host tools → honest blocked/fail in the JSON (do not claim green).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

die() { echo "run_stage0_linux FAIL: $*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

have node || die "node not found.
  This H200 account has no apt/sudo. Install Node ≥20 as your user, then re-run:
    conda install -y -c conda-forge \"nodejs>=20\"
  or:
    curl -fsSL https://nodejs.org/dist/v22.14.0/node-v22.14.0-linux-x64.tar.xz -o /tmp/node.tar.xz
    mkdir -p \"\$HOME/.local/node\"
    tar -xJf /tmp/node.tar.xz -C \"\$HOME/.local/node\" --strip-components=1
    export PATH=\"\$HOME/.local/node/bin:\$PATH\"
  Then: node -v && npm -v && bash scripts/run_stage0_linux.sh"
have npm || die "npm not found"
have python3 || have python || die "python3 not found"

NODE_BIN=node
NPM_BIN=npm
if have python3; then PY=python3; else PY=python; fi

NODE_MAJOR="$("$NODE_BIN" -p "process.versions.node.split('.')[0]")"
[[ "$NODE_MAJOR" -ge 20 ]] || die "Node ≥20 required (have $($NODE_BIN -v))"

echo "== Stage 0 linux spike @ $ROOT =="
echo "  node=$($NODE_BIN -v) npm=$($NPM_BIN -v) python=$($PY -V 2>&1)"
echo "  user=$(id -un) sudo=not-used"

if [[ ! -d .venv ]]; then
  echo "== python venv =="
  "$PY" -m venv .venv || die "venv failed (need python3-venv or conda python)"
fi
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install -q -U pip
python -m pip install -q -r requirements.txt

if [[ ! -d node_modules/better-sqlite3-multiple-ciphers ]]; then
  echo "== npm install (SQLCipher + Electron; may need g++/make already on PATH) =="
  "$NPM_BIN" install
fi

mkdir -p results
export PYTHONIOENCODING=utf-8
export STAGE0_IPC_ROUNDS="${STAGE0_IPC_ROUNDS:-2000}"

echo "== Q2 Sudachi parity =="
python harness/sudachi_parity.py | tee results/q2-latest.json

echo "== Q4 keychain / libsecret =="
python harness/keychain_roundtrip.py | tee results/q4-latest.json

echo "== Q1 SQLCipher + WAL + mmap =="
set +e
"$NPM_BIN" run probe:sqlcipher | tee results/q1-node-latest.log
Q1_RC=${PIPESTATUS[0]}
set -e
if [[ "$Q1_RC" -ne 0 ]]; then
  echo "WARN: Q1 failed (often missing build-essential / node-gyp). See results/q1-node-latest.log" >&2
fi

echo "== Q3 Electron utilityProcess =="
run_electron() {
  if [[ -n "${DISPLAY:-}" ]]; then
    npx electron harness/utility_process_electron.cjs
    return
  fi
  if have xvfb-run; then
    xvfb-run -a npx electron harness/utility_process_electron.cjs
    return
  fi
  if have Xvfb; then
    # User-space fake display — no sudo.
    local disp=":93"
    Xvfb "$disp" -screen 0 1280x720x24 >/tmp/stage0-xvfb.log 2>&1 &
    local xpid=$!
    sleep 0.5
    DISPLAY="$disp" npx electron harness/utility_process_electron.cjs
    local rc=$?
    kill "$xpid" 2>/dev/null || true
    return "$rc"
  fi
  echo "WARN: no DISPLAY/xvfb — Electron Q3 will likely fail on headless H200" >&2
  npx electron harness/utility_process_electron.cjs
}
set +e
run_electron | tee results/q3-electron-latest.log
Q3_RC=${PIPESTATUS[0]}
set -e
if [[ "$Q3_RC" -ne 0 ]]; then
  echo "WARN: Q3 exited $Q3_RC" >&2
fi

DAY="$(date -u +%Y-%m-%d)"
OUT="results/stage0-linux-${DAY}.json"
python harness/write_os_report.py --os linux --out "$OUT"

echo ""
echo "== Stage 0 linux report: $OUT =="
python - <<PY
import json
from pathlib import Path
r = json.loads(Path("$OUT").read_text(encoding="utf-8"))
print(json.dumps(r.get("go_no_go"), indent=2))
statuses = {row["id"]: row.get("status") for row in r.get("results") or []}
print("statuses:", statuses)
if any(statuses.get(x) == "fail" for x in ("Q1", "Q2", "Q3", "Q4")):
    raise SystemExit(1)
if any(statuses.get(x) == "blocked" for x in ("Q3", "Q4")):
    print("NOTE: Q3/Q4 blocked on this host (common on headless H200). Desktop linux re-run or founder-waive.")
PY

echo "Copy $OUT back to the Windows checkout for the spike results table."
