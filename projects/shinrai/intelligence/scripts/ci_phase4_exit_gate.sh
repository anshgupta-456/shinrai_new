#!/usr/bin/env bash
# P4-M10 Production Exit Gate (hermetic CI + optional live Spark on H200).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8
export SIL_METRICS_ENABLED="${SIL_METRICS_ENABLED:-1}"

echo "== sil package gates =="
python -m pytest -q --tb=line
python -m mypy sil
python -m ruff check sil tests
python -c "import sys; sys.stdout.reconfigure(encoding='utf-8'); from importlinter.cli import lint_imports; raise SystemExit(lint_imports())"

echo "== phase4 exit gate (hermetic) =="
python scripts/ci_phase4_exit_gate.py --json "$@"

echo "ci_phase4_exit_gate.sh: OK"
