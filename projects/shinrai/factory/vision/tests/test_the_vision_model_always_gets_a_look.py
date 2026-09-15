"""Every drawing reaches the vision model. Pipeline A cannot finish a job alone."""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import pytest

pytest.importorskip("factory_kernel")

import pipeline_a  # noqa: E402


def _source() -> str:
    return inspect.getsource(pipeline_a.run_pipeline_a)


def test_pipeline_a_cannot_finish_a_job_alone() -> None:
    src = _source()
    assert "return PipelineAResult" in src
    whole = inspect.getsource(pipeline_a)
    assert "_finalize" not in whole


def test_skip_score_is_not_computed() -> None:
    """No combined skip score, no job-level confidence field, no env knob."""
    src = inspect.getsource(pipeline_a)
    assert "combined_conf" not in src
    assert "FACTORY_PIPELINE_A_MIN_CONF" not in src
    assert "MIN_CONF" not in src
    assert "skipped_vlm" not in src
    import dataclasses

    fields = {f.name for f in dataclasses.fields(pipeline_a.PipelineAResult)}
    assert "confidence" not in fields
    assert "skipped_vlm" not in fields


def test_the_fugu_job_cannot_close_without_the_model() -> None:
    import factory_pipeline

    assert not hasattr(factory_pipeline, "_finalize_pipeline_a")
    src = inspect.getsource(factory_pipeline)
    assert "pipeline_a_skipped_vlm" not in src
    assert "FACTORY_PIPELINE_A_MIN_CONF" not in src
    assert "pipeline_a_confidence" not in src


def test_cad_j_does_not_skip_the_model() -> None:
    import cad_j_planner
    from cad_j_planner import _pick_next_action

    import inspect as _i
    assert "skipped_vlm" not in _i.signature(_pick_next_action).parameters
    action = _pick_next_action(confidence=0.99, unknowns=[], verify_ok=True)
    assert action == "emit_cad_ir_then_validate", action
    src = _i.getsource(cad_j_planner)
    assert "skip_vlm_deterministic" not in src
    assert "skipped_vlm" not in src
    assert "0.72" not in src
