#!/usr/bin/env bash
# P5-M10 Phase 5 exit gate wrapper
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
exec python scripts/ci_phase5_exit_gate.py "$@"
