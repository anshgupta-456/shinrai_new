#!/usr/bin/env bash
# S3-M11 — Zero-Persistence Auditor CI gate (thin wrapper).
# Prefer: uv run python scripts/ci_auditor_gate.py
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
uv run python scripts/ci_auditor_gate.py
