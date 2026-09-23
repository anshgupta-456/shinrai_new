"""READ is a table of named functions. A typo is KeyError, never a silent skip."""
from __future__ import annotations

import pytest

from drawing_pipeline.ocr import ENGINES, FUNCTIONS, call


def test_every_read_function_is_listed_by_name() -> None:
    assert tuple(FUNCTIONS) == (
        "normalize",
        "pdftext",
        "coords.to_page",
        "coords.round_trip",
        "coords.round_trip_rotated",
        "clusters.ink",
        "regions.form",
        "refiner.run_ladder",
        "refiner.apply",
        "consensus.settle",
        "consensus.prefer_settled",
        "live.original",
        "live.readers",
        "read.cached",
    )
    assert tuple(ENGINES) == ("paddle", "uocr")


def test_call_dispatches_by_name() -> None:
    out = call("normalize", "Φ12 ± 0.02")
    assert out["normalized_text"] == "φ12 ±0.02"


def test_an_unknown_name_raises_rather_than_doing_nothing() -> None:
    with pytest.raises(KeyError):
        call("greyscale")


def test_engine_modules_exist_as_files() -> None:
    """Listed in ENGINES, importable later — 0c must not import them."""
    from pathlib import Path

    import drawing_pipeline.ocr as ocr

    root = Path(ocr.__file__).resolve().parent
    assert (root / "paddle.py").is_file()
    assert (root / "unlimited.py").is_file()
    assert all(":" in path for path in ENGINES.values())


def test_importing_the_ocr_package_does_not_load_linear8() -> None:
    """A fresh process: collection of vision tests must not poison this gate."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    script = """
import sys
import drawing_pipeline.ocr as ocr
assert ocr.ENGINES["paddle"].endswith(":parse_body")
assert "linear8" not in sys.modules
assert "cv2" not in sys.modules
assert "drawing_pipeline.ocr.paddle" not in sys.modules
assert "drawing_pipeline.ocr.unlimited" not in sys.modules
assert "drawing_pipeline.ocr.treatments" not in sys.modules
"""
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=root,
        env={**os.environ, "PYTHONPATH": str(root)},
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
