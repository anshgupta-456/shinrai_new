"""A dimension naming a shape the model does not contain is evidence being thrown away.

MEASURED 2026-09-10, 3d_1.png on the Phase-0 box. The IR carried dimensions
`plate1.w = 1830` and `plate1.h = 500` against entities that were two CIRCLES — `disk`
Ø9710 and `inner` Ø9640, pixel coordinates escaping as millimetres. `resolve` looks a
target up in the entity map, finds nothing and continues, which is correct for resolve:
it cannot place a number on a shape that is not there. But nobody said so. The reader had
read a plate and modelled a nine-metre disk, both halves of that contradiction sat on the
IR at once, and the job shipped `status: ready` with the plate dimensions dropped in
silence.

Hard, because numbers the drawing states are missing from the solid and the part may not
be the shape that was ordered. NOT a NO_GEOMETRY code — always-emit still hands over the
best model there is.
"""
from __future__ import annotations

from factory_kernel.clarify_policy import blocks_geometry, is_hard
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.verify import verify_sketch_ir


def _ir(dimensions: list[dict]) -> object:
    parsed = parse_sketch_ir({
        "units": "mm",
        "entities": [
            {"kind": "circle", "id": "disk", "center": [50.0, 50.0], "diameter": 100.0},
        ],
        "ops": [{"kind": "extrude", "profile": "disk", "height": 3.0, "op": "add"}],
        "dimensions": dimensions,
    })
    assert parsed.ir is not None
    return parsed.ir


def _codes(ir) -> list[str]:
    return [i.code for i in verify_sketch_ir(ir).issues]


def test_the_measured_case_is_reported() -> None:
    """plate1 dimensions against a disk-only model."""
    codes = _codes(_ir([
        {"id": "w1", "type": "linear", "target": "plate1.w", "value": 1830.0, "source": "vlm"},
        {"id": "h1", "type": "linear", "target": "plate1.h", "value": 500.0, "source": "vlm"},
    ]))
    assert "dimension_target_missing" in codes


def test_the_operator_is_told_which_ones() -> None:
    report = verify_sketch_ir(_ir([
        {"id": "w1", "type": "linear", "target": "plate1.w", "value": 1830.0, "source": "vlm"},
    ]))
    issue = next(i for i in report.issues if i.code == "dimension_target_missing")
    assert "plate1.w" in issue.message_en and "plate1.w" in issue.message_ja
    assert issue.severity == "error"


def test_a_dimension_on_a_real_entity_is_not_reported() -> None:
    """The guard must not fire on a model whose numbers land somewhere."""
    codes = _codes(_ir([
        {"id": "d1", "type": "diameter", "target": "disk", "value": 100.0, "source": "vlm"},
    ]))
    assert "dimension_target_missing" not in codes


def test_scalar_targets_are_not_entities_and_must_not_trip_it() -> None:
    """`thickness`, `t`, `height` and `<id>.t` are read by resolve as scalars, not shapes.

    Flagging these would fire on nearly every drawing and make the code worthless.
    """
    for target in ("thickness", "t", "depth", "extrude", "height", "disk.t"):
        codes = _codes(_ir([
            {"id": "t1", "type": "linear", "target": target, "value": 3.0, "source": "ocr_callout"},
        ]))
        assert "dimension_target_missing" not in codes, target


def test_a_dimension_on_a_FEATURE_is_not_reported() -> None:
    """Features are legitimate targets too — resolve falls back to them for holes."""
    parsed = parse_sketch_ir({
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate1", "corner": [0.0, 0.0], "width": 110.0, "height": 110.0}],
        "features": [{"kind": "hole", "id": "h1", "center": [20.0, 20.0], "diameter": 8.2}],
        "ops": [{"kind": "extrude", "profile": "plate1", "height": 1.6, "op": "add"}],
        "dimensions": [{"id": "d1", "type": "diameter", "target": "h1", "value": 8.2, "source": "ocr_callout"}],
    })
    assert parsed.ir is not None
    assert "dimension_target_missing" not in [i.code for i in verify_sketch_ir(parsed.ir).issues]


def test_policy_is_hard_but_still_ships_a_model() -> None:
    assert is_hard("dimension_target_missing")
    # The contradiction is worth blocking a QUOTE over, not worth refusing to build.
    assert blocks_geometry(["dimension_target_missing"]) is False


def test_an_orphaned_HOLE_target_is_left_to_feature_count_underfit() -> None:
    """Calibration, measured over all 13 fixtures on 2026-09-10.

    The broad version of this check fired on 9 of them, including complex_drawing_1 which
    PASSES the gate. Orphan ratios ran 0.94 / 0.82 / 0.80 / 0.69 with no threshold that
    separates a broken read from a working one, because orphaned hole targets are ORDINARY:
    the reader measures holes the feature lane does not realize, and feature_count_underfit
    already reports exactly that. A second hard code saying the same thing devalues both.
    """
    for target in ("h1", "h2_center", "h1.center_x", "h3.center.y", "bolt_circle_1", "cf1"):
        codes = _codes(_ir([
            {"id": "d1", "type": "linear", "target": target, "value": 20.0, "source": "vlm"},
        ]))
        assert "dimension_target_missing" not in codes, target


def test_an_orphaned_PROFILE_extent_still_fires() -> None:
    """`plate1.w` against a circle-only model is the reader measuring one shape and
    building another — which is 3d_1, and is the whole point of the code."""
    for target in ("plate1.w", "plate2.h", "slot1.w"):
        codes = _codes(_ir([
            {"id": "d1", "type": "linear", "target": target, "value": 1830.0, "source": "vlm"},
        ]))
        assert "dimension_target_missing" in codes, target
