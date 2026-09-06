"""An op naming a profile the reader never declared must not destroy the reading.

MEASURED 2026-09-07 on the customer corpus: the Qwen3.5-9B read easy_drawing_1 and
complex_drawing_2 and both were lost to `extrude profile 'bc1' not found in entities`,
so two sheets the model HAD read arrived downstream with no geometry at all and the OCR
guess shipped in their place (282 x 80 for an 80 x 80 flange). The dangling name is a
bookkeeping slip in the model's own answer, not evidence that the shape it drew is wrong.
"""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir


def _codes(result) -> set[str]:
    return {c.code for c in (result.clarify or [])}


def test_sole_entity_rebinds_and_keeps_the_geometry() -> None:
    res = parse_sketch_ir({
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0],
                      "width": 495, "height": 660}],
        "ops": [{"kind": "extrude", "profile": "bc1", "height": 6.0}],
    })
    assert res.ir is not None, "the reading must survive a dangling profile name"
    rect = res.ir.entities[0]
    assert (rect.width, rect.height) == (495, 660)
    assert [op.profile for op in res.ir.ops] == ["plate"]
    assert "op_profile_rebound" in _codes(res)


def test_one_closed_profile_among_construction_lines_is_unambiguous() -> None:
    res = parse_sketch_ir({
        "units": "mm",
        "entities": [
            {"kind": "line", "id": "cl1", "start": [0, 0], "end": [10, 0]},
            {"kind": "rect", "id": "outline", "corner": [0, 0], "width": 72, "height": 54},
            {"kind": "line", "id": "cl2", "start": [0, 0], "end": [0, 10]},
        ],
        "ops": [{"kind": "extrude", "profile": "ghost", "height": 8.0}],
    })
    assert res.ir is not None
    assert [op.profile for op in res.ir.ops] == ["outline"]
    assert "op_profile_rebound" in _codes(res)


def test_ambiguous_drops_the_op_rather_than_guessing_a_body() -> None:
    res = parse_sketch_ir({
        "units": "mm",
        "entities": [
            {"kind": "rect", "id": "a", "corner": [0, 0], "width": 80, "height": 80},
            {"kind": "rect", "id": "b", "corner": [0, 0], "width": 72, "height": 54},
        ],
        "ops": [{"kind": "extrude", "profile": "nope", "height": 8.0}],
    })
    assert res.ir is not None, "both shapes are still a reading"
    assert len(res.ir.entities) == 2
    assert res.ir.ops == [], "with two candidate bodies, picking one would be an invention"
    assert "op_profile_missing" in _codes(res)


def test_a_resolvable_profile_is_left_alone() -> None:
    res = parse_sketch_ir({
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0],
                      "width": 100, "height": 50}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
    })
    assert res.ok, res.errors
    assert _codes(res) == set()


def test_a_cut_is_never_rebound_onto_the_body_it_would_remove() -> None:
    """MEASURED on complex_drawing_2: two window cutouts the model named but never drew
    became `extrude main_plate add; cut main_plate; cut main_plate` and the 500 x 480
    panel emitted as nothing at all — the part subtracted from itself."""
    res = parse_sketch_ir({
        "units": "mm",
        "entities": [{"kind": "rect", "id": "main_plate", "corner": [0, 0],
                      "width": 500, "height": 480}],
        "ops": [
            {"kind": "extrude", "profile": "main_plate", "height": 2.0, "op": "add"},
            {"kind": "extrude", "profile": "cutout1", "height": 2.0, "op": "cut"},
            {"kind": "extrude", "profile": "cutout2", "height": 2.0, "op": "cut"},
        ],
    })
    assert res.ir is not None
    assert [(o.profile, getattr(o, "op", "add")) for o in res.ir.ops] == [("main_plate", "add")]
    assert _codes(res) == {"op_profile_missing"}, "the missing cutouts are the finding"
