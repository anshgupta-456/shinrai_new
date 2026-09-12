"""A repair that only the main route can reach is a repair that does not exist.

MEASURED 2026-09-12. The targeted repair loop lives in the Mechanical Review stage, and
the degraded-VLM and OCR-fallback branches return through `finalize_verified` hundreds
of lines before that stage runs. An 80 x 80 flange whose VLM lane failed therefore kept
`path_geometry_invalid` and a score of 0.00 through two full runs, while the repair that
takes it to a built, reviewable plate sat one branch away.

This is the second instance of that exact miss -- the first is recorded in
`factory_pipeline` above `_REPAIRABLE` ("Registering an operator is not the same as
being able to reach it") -- so the repair now runs in the shared tail every route
returns through, and these tests hold it there.
"""
from __future__ import annotations

import factory_pipeline
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.verify import verify_sketch_ir

THE_LOOP = [
    {"kind": "line", "to": [80.0, 0.0]},
    {"kind": "arc", "to": [80.0, 40.0], "radius": 5.0, "sweep": "ccw", "large": False},
    {"kind": "line", "to": [62.0, 40.0]},
    {"kind": "line", "to": [62.0, 60.1]},
    {"kind": "arc", "to": [80.0, 60.1], "radius": 5.0, "sweep": "cw", "large": False},
    {"kind": "line", "to": [80.0, 80.0]},
    {"kind": "arc", "to": [62.0, 80.0], "radius": 5.0, "sweep": "ccw", "large": False},
    {"kind": "line", "to": [62.0, 60.1]},
    {"kind": "line", "to": [62.0, 40.0]},
    {"kind": "arc", "to": [80.0, 40.0], "radius": 5.0, "sweep": "cw", "large": False},
    {"kind": "line", "to": [80.0, 0.0]},
]
OCR = "80 80 R5 t8 SUS304 4-M8 P.C.D85 4-M5 φ12"


def _ir(segments=THE_LOOP):
    parsed = parse_sketch_ir({
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [
            {"kind": "path", "id": "outline", "start": [0.0, 0.0], "closed": True,
             "segments": segments},
            {"kind": "circle", "id": "circle_center", "center": [40.0, 40.0], "diameter": 12.0},
        ],
        "features": [],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 80.0, "target": "outline.w", "source": "vlm"},
            {"type": "linear", "id": "h", "value": 80.0, "target": "outline.h", "source": "vlm"},
        ],
        "ops": [{"kind": "extrude", "profile": "outline", "height": 8.0}],
    })
    assert parsed.ir is not None, parsed.errors
    return parsed.ir


def test_the_degraded_tail_repairs_what_the_review_stage_would_have() -> None:
    ir = _ir()
    report = verify_sketch_ir(ir, ocr_text=OCR)
    assert "path_geometry_invalid" in [i.code for i in report.issues]

    result = factory_pipeline.finalize_verified(
        ir, report, ocr_text=OCR, vision_degraded=True
    )
    assert result.ir is not None, result.errors
    outline = next(e for e in result.ir.entities if e.id == "outline")
    assert type(outline).__name__ == "RectEntity"
    assert (outline.width, outline.height) == (80.0, 80.0)
    codes = {c.code for c in result.ir.clarify}
    assert "outline_rebuilt" in codes and "path_geometry_invalid" not in codes, codes
    stamped = (result.ir.metadata or {}).get("verify_report") or {}
    assert stamped.get("score", 0) > report.score


def test_the_stamped_report_is_the_one_that_judged_the_repair() -> None:
    """A report stamped from before the repair would describe a model nobody has."""
    ir = _ir()
    report = verify_sketch_ir(ir, ocr_text=OCR)
    result = factory_pipeline.finalize_verified(ir, report, ocr_text=OCR)
    stamped = (result.ir.metadata or {}).get("verify_report") or {}
    assert "path_geometry_invalid" not in [i.get("code") for i in stamped.get("issues") or []]


def test_a_caller_that_has_already_repaired_is_not_repaired_again() -> None:
    ir = _ir()
    report = verify_sketch_ir(ir, ocr_text=OCR)
    result = factory_pipeline.finalize_verified(ir, report, ocr_text=OCR, repair=False)
    outline = next(e for e in result.ir.entities if e.id == "outline")
    assert type(outline).__name__ == "PathEntity"


def test_a_sound_model_is_untouched() -> None:
    square = [{"kind": "line", "to": [80.0, 0.0]}, {"kind": "line", "to": [80.0, 80.0]},
              {"kind": "line", "to": [0.0, 80.0]}, {"kind": "line", "to": [0.0, 0.0]}]
    ir = _ir(square)
    report = verify_sketch_ir(ir, ocr_text=OCR)
    result = factory_pipeline.finalize_verified(ir, report, ocr_text=OCR)
    outline = next(e for e in result.ir.entities if e.id == "outline")
    assert type(outline).__name__ == "PathEntity"
    assert "outline_rebuilt" not in {c.code for c in result.ir.clarify}


def test_the_repairable_set_is_the_same_one_the_review_stage_uses() -> None:
    """One set, so the two entry points cannot drift apart again."""
    source = (factory_pipeline.__file__ or "")
    assert "path_geometry_invalid" in factory_pipeline.REPAIRABLE_CODES
    with open(source, encoding="utf-8") as fh:
        body = fh.read()
    assert "_REPAIRABLE = REPAIRABLE_CODES" in body
