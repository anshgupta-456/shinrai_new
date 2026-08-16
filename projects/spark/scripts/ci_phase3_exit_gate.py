"""S3-M12 Phase 3 exit gate — operator entrypoint for the H200.

Runs the OCR kind hardware tests plus the full exit-gate module. Does not invent
weights: missing ``SPARKGATE_*_GGUF`` variables cause pytest skips, never silent passes.

Usage (on the H200)::

    export SPARKGATE_MODEL_GGUF=/path/to/genius.gguf
    export SPARKGATE_OCR_GGUF=/path/to/model.gguf
    gpurun -g 1 uv run python scripts/ci_phase3_exit_gate.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    os.chdir(root)

    missing = [name for name in ("SPARKGATE_MODEL_GGUF", "SPARKGATE_OCR_GGUF") if not os.environ.get(name)]
    if missing:
        print(
            "warning: unset " + ", ".join(missing) + " — GPU tests will skip rather than fail",
            file=sys.stderr,
        )

    import pytest

    return pytest.main(
        [
            "-m",
            "gpu",
            "-v",
            "--tb=short",
            "tests/gpu/test_real_ocr_model.py",
            "tests/gpu/test_phase3_exit_gate.py",
            *sys.argv[1:],
        ]
    )


if __name__ == "__main__":
    raise SystemExit(main())
