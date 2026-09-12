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


class _Report:
    """The two fields `repair_verifies_better` reads, and nothing else."""

    def __init__(self, score: float, codes: list[str], ok: bool = False) -> None:
        self.ok, self.score = ok, score
        self.issues = [type("I", (), {"code": c})() for c in codes]


_DECLARED = [type("C", (), {"code": "outline_rebuilt"})()]


# ── the second way in ──────────────────────────────────────────────────────────────

#: A notch traced back and forth. Every arc in it is possible, so `path_geometry_invalid`
#: never fires -- the boundary is simply not one, because (80, 40) is on it twice.
THE_NOTCH = [
    {"kind": "line", "to": [80.0, 0.0]},
    {"kind": "line", "to": [80.0, 80.0]},
    {"kind": "line", "to": [62.0, 40.0]},
    {"kind": "line", "to": [62.0, 80.0]},
    {"kind": "line", "to": [62.0, 40.0]},
    {"kind": "line", "to": [0.0, 80.0]},
]


def test_a_self_crossing_outline_reaches_the_repair_on_its_own() -> None:
    """The rebuild used to be reached only INCIDENTALLY, by an impossible arc happening
    to sit in the same loop. MEASURED 2026-09-12: once `_extent_already_satisfies` read
    a path properly, that incidental trigger went away and a self-crossing outline
    shipped as-is. `outline_self_crossing` is its own repairable condition for that
    reason, and this holds the second door open."""
    ir = _ir(THE_NOTCH)
    report = verify_sketch_ir(ir, ocr_text=OCR)
    codes = {i.code for i in report.issues}
    assert "outline_self_crossing" in codes, codes
    assert "path_geometry_invalid" not in codes, "the arcs here are all possible"

    result = factory_pipeline.finalize_verified(ir, report, ocr_text=OCR)
    assert result.ir is not None, result.errors
    outline = next(e for e in result.ir.entities if e.id == "outline")
    assert type(outline).__name__ != "PathEntity", "the crossing boundary is still there"


def test_the_operator_is_told_the_shape_was_rebuilt() -> None:
    """The whole point of the repair is that a human looks at the shape before quoting.
    A rebuild nobody is told about is worse than no rebuild: it is a part the drawing
    does not contain, presented as if it were read."""
    ir = _ir(THE_NOTCH)
    report = verify_sketch_ir(ir, ocr_text=OCR)
    result = factory_pipeline.finalize_verified(ir, report, ocr_text=OCR)
    assert "outline_rebuilt" in {c.code for c in result.clarify}
    assert "outline_rebuilt" in {c.code for c in result.ir.clarify}
    stamped = (result.ir.metadata or {}).get("verify_report") or {}
    assert "outline_rebuilt" in {i.get("code") for i in stamped.get("issues") or []}
    assert (result.ir.metadata or {}).get("outline_rebuilt_from_extent") == ["outline"]


def test_the_rebuild_earns_its_place_without_moving_the_score() -> None:
    """THE SCORE IS AN AGGREGATE AND THIS SHEET HAS TWO FAULTS. Its hole count is short
    as well, which holds the score at 0.30 whatever happens to the outline -- so the old
    `after.score > before.score` rule threw the rebuild away and left the operator a
    boundary the drawing does not contain, because of an unrelated problem with the
    holes. What the repair actually did is retire `outline_self_crossing` and raise only
    the `outline_rebuilt` it declares. That is the improvement, and it is visible in the
    issues even when the number does not move."""
    ir = _ir(THE_NOTCH)
    report = verify_sketch_ir(ir, ocr_text=OCR)
    result = factory_pipeline.finalize_verified(ir, report, ocr_text=OCR)
    stamped = (result.ir.metadata or {}).get("verify_report") or {}
    was = {i.code for i in report.issues}
    now = {i.get("code") for i in stamped.get("issues") or []}
    assert "outline_self_crossing" in was - now, "the fault it was invoked for is retired"
    assert now - was <= {"outline_rebuilt"}, now - was
    assert stamped.get("score") == report.score, "and it did so without moving the score"


def test_a_repair_that_retires_nothing_is_still_refused() -> None:
    """`repair_verifies_better` widens the rule; it must not open it. A candidate that
    leaves every problem standing has not earned anything."""
    ir = _ir(THE_NOTCH)
    before = verify_sketch_ir(ir, ocr_text=OCR)
    assert factory_pipeline.repair_verifies_better(before, before, []) is False
    assert factory_pipeline.repair_verifies_better(before, before, _DECLARED) is False


def test_a_repair_may_not_introduce_what_it_did_not_declare() -> None:
    """A candidate that fixes one thing and breaks another is a regression, whatever it
    does to the score."""
    fixed_but_broke = _Report(0.4, ["feature_count_underfit", "holes_off_plate"])
    before = _Report(0.3, ["feature_count_underfit", "outline_self_crossing"])
    assert factory_pipeline.repair_verifies_better(before, fixed_but_broke, _DECLARED) is True,         "a higher score is still accepted on its own terms"
    flat = _Report(0.3, ["feature_count_underfit", "holes_off_plate"])
    assert factory_pipeline.repair_verifies_better(before, flat, _DECLARED) is False,         "flat score, and it introduced a fault it never declared"
