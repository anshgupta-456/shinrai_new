"""Which part was modelled, and who chose it, reaches the job on every exit.

Audit 2026-09-24, finding G1. `_stamp_part_scope` ran on the main route and the degraded
merge only. The better-read swap in the public wrapper returns Pipeline A's IR, which never
had `parts` or `multi_part_autoselected`; the grounded and degenerate Pipeline A routes
return through `finalize_verified`, which never stamps it; and the OCR fallback wrote
`multi_part_autoselected: False` explicitly. Each shipped a part the PIPELINE chose with
nothing saying so, and an empty part list, so the picker was empty and /split refused.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import factory_pipeline as fp  # noqa: E402
from factory_kernel.ir import parse_sketch_ir  # noqa: E402

CATALOG = [
    {"id": "part-01", "label": "①", "page": 1, "bbox": [0.0, 0.0, 0.5, 1.0]},
    {"id": "part-02", "label": "②", "page": 1, "bbox": [0.5, 0.0, 1.0, 1.0]},
]


def _result(**meta):
    ir = {
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 300.0, "height": 200.0}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
        "metadata": dict(meta),
    }
    res = parse_sketch_ir(ir)
    assert res.ir is not None
    return res


def _run(result, scope):
    token = fp._PART_SCOPE.set(scope)
    try:
        return fp._stamp_part_scope_everywhere(result)
    finally:
        fp._PART_SCOPE.reset(token)


def test_a_part_the_pipeline_chose_is_flagged_on_an_exit_that_forgot() -> None:
    out = _run(_result(), {"catalog": CATALOG, "selected": "part-01", "autoselected": True})
    meta = out.ir.metadata
    assert meta["multi_part_autoselected"] is True
    assert meta["part_selected_by"] == "pipeline"
    assert [p.id for p in out.ir.parts] == ["part-01", "part-02"]
    assert out.ir.selected_part_id == "part-01"


def test_an_exit_that_wrote_false_does_not_outvote_the_run() -> None:
    out = _run(_result(multi_part_autoselected=False),
               {"catalog": CATALOG, "selected": "part-01", "autoselected": True})
    assert out.ir.metadata["multi_part_autoselected"] is True


def test_a_part_the_operator_chose_is_recorded_as_theirs() -> None:
    out = _run(_result(), {"catalog": CATALOG, "selected": "part-02", "autoselected": False})
    assert out.ir.metadata["multi_part_autoselected"] is False
    assert out.ir.metadata["part_selected_by"] == "operator"


def test_a_joined_document_is_left_alone() -> None:
    out = _run(_result(keep_all_bodies=True, pages_modelled=[1, 2]),
               {"catalog": CATALOG, "selected": "part-01", "autoselected": True})
    assert "multi_part_autoselected" not in out.ir.metadata
    assert out.ir.parts == []


def test_no_catalog_changes_nothing() -> None:
    out = _run(_result(), None)
    assert "multi_part_autoselected" not in out.ir.metadata
