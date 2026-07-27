"""Executes the import-linter contracts that encode §6 of the design.

CI runs ``lint-imports`` as its own step for a readable failure report. This test
exists so that a bare ``pytest`` run also fails on a layering violation — otherwise
the contracts only hold on the machines that remember the extra command.

The console script is located relative to ``sys.executable`` rather than through
``PATH``: in both venv layouts it sits beside the interpreter, so this works whether
pytest was launched by ``uv run``, by an activated venv, or by an IDE.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG = PROJECT_ROOT / "pyproject.toml"
LINT_IMPORTS = Path(sys.executable).with_name(
    "lint-imports.exe" if os.name == "nt" else "lint-imports"
)


def test_import_linter_contracts_hold() -> None:
    assert LINT_IMPORTS.is_file(), (
        f"import-linter is not installed at {LINT_IMPORTS}; run `uv sync`"
    )
    result = subprocess.run(  # noqa: S603 — fixed argv, no shell, no user input
        # --no-cache: a stale cache must never be able to hide a violation.
        [str(LINT_IMPORTS), "--config", str(CONFIG), "--no-cache"],
        capture_output=True,
        # Explicit UTF-8, not `text=True`: import-linter prints a box-drawing
        # banner, and the locale codec on Windows (cp1252) cannot decode it, which
        # fails the test on output rather than on a contract.
        encoding="utf-8",
        errors="replace",
        cwd=PROJECT_ROOT,
        check=False,
    )
    assert result.returncode == 0, f"\n{result.stdout}\n{result.stderr}"
