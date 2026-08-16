#!/usr/bin/env python3
"""S3-M11 — Zero-Persistence Auditor CI gate.

Runs compose validation + sidecar integration (clean / violation / lifecycle / reuse).
The completion gate ``privacy_writable_persistent_mounts == 0`` is asserted inside those tests.

Usage (from projects/spark)::

    uv run python scripts/ci_auditor_gate.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "tests/architecture/test_compose_stateless.py",
        "tests/architecture/test_auditor_sidecar_architecture.py",
        "tests/integration/test_auditor_sidecar.py",
        "-q",
        "--tb=line",
    ]
    print("==>", " ".join(cmd))
    subprocess.run(cmd, cwd=ROOT, check=True)  # noqa: S603 — fixed argv, local pytest
    print("==> S3-M11 CI auditor gate OK")


if __name__ == "__main__":
    main()
