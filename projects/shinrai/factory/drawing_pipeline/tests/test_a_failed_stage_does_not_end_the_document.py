"""P0 — §7A.4 holds on every stage, not only on READ.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The spec says "one failure is one empty collection, recorded, never
swallowed", and `isolate()` was applied in exactly one place: `_read_isolated`,
per page. Stages 4 through 9 had none, so a single bad OCR row could — and on
`596-BIN` did — destroy the whole document from inside Stage 7.

Fixing the two partial lookups removes the crash we know about. This removes
the CLASS: whatever raises next costs its own stage and nothing else, the job
still reaches DELIVER, and the reason is on the record.
"""
from __future__ import annotations

import pytest

from drawing_pipeline.pipeline import STAGES, call


def _blank():
    import numpy as np

    return np.full((160, 200), 255, dtype="uint8")


def _job(**extra):
    page = _blank()
    ocr = ({"id": "ocr_001", "text": "30", "normalized_text": "30",
            "bbox": (40.0, 8.0, 72.0, 26.0)},)
    return call("pipeline.run", "job_iso",
                pages=({"gray": page, "binary": page, "ocr": ocr, "dpi": 200.0},),
                **extra)


def test_a_clean_run_records_no_stage_error():
    """Totality must not be bought by reporting failures that did not happen."""
    assert _job()["stage_errors"] == ()


@pytest.mark.parametrize("stage", ["assemble", "interpret", "represent", "build", "verify", "deliver"])
def test_a_raising_stage_is_recorded_and_the_document_continues(monkeypatch, stage):
    import drawing_pipeline.pipeline as mod

    def boom(_job):
        raise RuntimeError(f"{stage} exploded")

    monkeypatch.setitem(mod.STAGE_FNS, stage, boom)
    out = _job()

    assert out["stage_errors"], f"{stage} raised and nothing was recorded"
    assert any(stage in row for row in out["stage_errors"])
    assert any("RuntimeError" in row for row in out["stage_errors"])
    # the document survived: it is still the job dict, not an exception
    assert out["document_id"] == "job_iso"
    assert "verify_report" in out


def test_every_stage_is_isolated_not_just_read():
    """The bug was that ONE stage had isolation. Assert the funnel, so a
    later refactor cannot quietly narrow it back to `read`."""
    import ast
    import importlib
    import inspect

    import drawing_pipeline.pipeline as mod

    # `runtime/__init__.py` does `from ...isolate import isolate`, which rebinds
    # the package attribute `runtime.isolate` from the MODULE to the FUNCTION —
    # so `import drawing_pipeline.runtime.isolate as iso` hands back the function
    # and `getsource` then shows one def. Go through sys.modules instead.
    iso = importlib.import_module("drawing_pipeline.runtime.isolate")

    run = next(n for n in ast.walk(ast.parse(inspect.getsource(mod)))
               if isinstance(n, ast.FunctionDef) and n.name == "run")
    calls = {n.func.id for n in ast.walk(run) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert "staged" in calls, "run() must drive every stage through the isolating wrapper"

    wrapper = next(n for n in ast.walk(ast.parse(inspect.getsource(iso)))
                   if isinstance(n, ast.FunctionDef) and n.name == "staged")
    inner = {n.func.id for n in ast.walk(wrapper) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert "isolate" in inner, "the wrapper must actually isolate"
    assert len(STAGES) == 10, "all ten stages go through it, not a subset"
