"""An IR that declares a review note is not an IR that failed.

`parse_sketch_ir` reports ok=False for ANY clarify. Pipeline A must still verify
an IR that honestly carries a review note.
"""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import pipeline_a


def _source() -> str:
    return inspect.getsource(pipeline_a.run_pipeline_a)


def test_an_ir_with_a_note_is_not_bounced_before_review() -> None:
    src = _source()
    assert "if not parsed.ok or parsed.ir is None:" not in src, \
        "any clarify makes parsed.ok False; only a missing IR is a failed parse"
    assert "if parsed.ir is None:" in src


def test_pipeline_a_does_not_score_a_skip() -> None:
    src = inspect.getsource(pipeline_a)
    assert "combined_conf" not in src
    assert "skipped_vlm" not in src
    assert "FACTORY_PIPELINE_A_MIN_CONF" not in src
