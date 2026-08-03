#!/usr/bin/env bash
# Stage 0 platform spike — linux / H200 one-shot runner.
#
# Produces: results/stage0-linux-YYYY-MM-DD.json
# Docs: docs/architecture/desktop-stage0-spike.md
#
# Usage (on H200, from repo):
#   cd projects/shinrai/desktop/stage0
#   bash scripts/run_stage0_linux.sh
#
# Prereqs:
#   - Node ≥20, npm
#   - Python 3.11+ (3.12 preferred)
#   - build tools for native addons: g++ make python3
#   - for Q3 headless: xvfb-run (apt: xvfb)
#   - for Q4: libsecret + working D-Bus Secret Service (may be blocked on bare H200)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

die() { echo "run_stage0_linux FAIL: $*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "missing command: $1"; }

need node
need npm
need python3

NODE_MAJOR="$(node -p "process.versions.node.split('.')[0]")"
[[ "$NODE_MAJOR" -ge 20 ]] || die "Node ≥20 required (have $(node -v))"

echo "== Stage 0 linux spike @ $ROOT =="
echo "  node=$(node -v) npm=$(npm -v) python=$(python3 -V 2>&1)"

if [[ ! -d .venv ]]; then
  echo "== python venv =="
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install -q -U pip
python -m pip install -q -r requirements.txt

if [[ ! -d node_modules/better-sqlite3-multiple-ciphers ]]; then
  echo "== npm install (native SQLCipher + Electron) =="
  npm install
fi

mkdir -p results
export PYTHONIOENCODING=utf-8
export STAGE0_IPC_ROUNDS="${STAGE0_IPC_ROUNDS:-2000}"

echo "== Q2 Sudachi parity =="
python harness/sudachi_parity.py | tee results/q2-latest.json

echo "== Q4 keychain / libsecret =="
python harness/keychain_roundtrip.py | tee results/q4-latest.json

echo "== Q1 SQLCipher + WAL + mmap =="
npm run probe:sqlcipher | tee results/q1-node-latest.log

echo "== Q3 Electron utilityProcess =="
run_electron() {
  if [[ -n "${DISPLAY:-}" ]]; then
    npx electron harness/utility_process_electron.cjs
    return
  fi
  if command -v xvfb-run >/dev/null 2>&1; then
    xvfb-run -a npx electron harness/utility_process_electron.cjs
    return
  fi
  echo "WARN: no DISPLAY and no xvfb-run — trying Electron headless anyway" >&2
  npx electron harness/utility_process_electron.cjs
}
set +e
run_electron | tee results/q3-electron-latest.log
Q3_RC=${PIPESTATUS[0]}
set -e
if [[ "$Q3_RC" -ne 0 ]]; then
  echo "WARN: Q3 exited $Q3_RC (install xvfb if headless: sudo apt-get install -y xvfb)" >&2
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
bad = [k for k, v in statuses.items() if v not in {"pass"}]
# Q4 may honestly block on headless H200 without Secret Service — do not hard-fail the script.
if any(statuses.get(x) == "fail" for x in ("Q1", "Q2", "Q3")):
    raise SystemExit(1)
if statuses.get("Q4") == "blocked":
    print("NOTE: Q4 blocked on this host (typical for headless H200). Re-run on a desktop linux with libsecret, or founder-waive.")
PY

echo "Copy $OUT back into the Mac/Windows checkout and update docs/architecture/desktop-stage0-spike.md results table."
