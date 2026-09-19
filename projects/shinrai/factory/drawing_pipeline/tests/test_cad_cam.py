"""10d / Test 19: CAM records from stages 1–6. No solver, no OCCT, no STEP."""
from __future__ import annotations

from drawing_pipeline.cad import call


def test_19_ground_truth_cam_dialog():
    ir = {
        "features": (
            {"id": "o1", "feature_type": "outline", "params": {"width_mm": 306.0, "height_mm": 50.0}},
            {
                "id": "hpat",
                "feature_type": "hole_pattern",
                "params": {
                    "count": 3,
                    "pitch_mm": 143.0,
                    "offset_x_mm": 10.0,
                    "offset_y_mm": -10.0,
                    "diameter_mm": 12.0,
                },
            },
            {
                "id": "spat",
                "feature_type": "slot",
                "params": {
                    "width_mm": 17.0,
                    "height_mm": 12.0,
                    "angle_deg": 90.0,
                    "count": 3,
                    "pitch_mm": 143.0,
                    "offset_x_mm": 10.0,
                    "offset_y_mm": 11.0,
                },
            },
        ),
        "dimensions": ({"original_text": "3-M12", "geometry_refs": ("hpat",)},),
    }
    rows = call("cad.cam", ir)
    by_kind = {item["primitive"]: item for item in rows}
    rect = by_kind["rectangle"]
    assert rect["XL"] == 306.0
    assert rect["YL"] == 50.0
    assert rect.get("angle", 0) == 0
    circ = by_kind["circle"]
    assert circ["dia"] == 10.3
    assert circ["count"] == 3
    assert circ["pitch"] == 143.0
    assert circ["offsetX"] == 10.0
    assert circ["offsetY"] == -10.0
    ob = by_kind["obround"]
    assert ob["XL"] == 17.0
    assert ob["YL"] == 12.0
    assert ob["angle"] == 90.0
    assert ob["count"] == 3
    assert ob["pitch"] == 143.0
    assert ob["offsetX"] == 10.0
    assert ob["offsetY"] == 11.0


def test_cam_does_not_need_a_solved_sketch():
    rows = call("cad.cam", {"features": ({"id": "h1", "feature_type": "hole", "params": {"diameter_mm": 12.0}},)})
    assert rows[0]["primitive"] == "circle"
    assert rows[0]["dia"] == 12.0
    assert rows[0]["count"] == 1


from drawing_pipeline.cad.cam import CUTOUT_SHAPE, EMIT, PATTERNS


def _ir(*features):
    return {"features": features, "dimensions": ()}


def _feat(kind, **params):
    return {"id": "f1", "feature_type": kind, "params": params}


def test_the_whole_dialog_palette_is_reachable():
    """§11.7 names nine primitives. One that no feature can produce is a
    box on the shop's dialog this pipeline can never fill."""
    assert set(EMIT) == {
        "circle", "obround", "square", "rounded_rect",
        "octagon", "hexagon", "cross", "kidney", "teardrop", "rectangle",
    }


def test_a_measured_cutout_becomes_its_own_primitive():
    """§6.5: 'a rectangular aperture, not a hole — a different primitive.'
    Before this, `cutout` reached the IR and dead-ended: cam consumed only
    outline/hole/hole_pattern/slot/thread."""
    for shape, primitive in CUTOUT_SHAPE.items():
        rows = call("cad.cam", _ir(_feat("cutout", shape=shape, width_mm=101.6, height_mm=370.0)))
        assert len(rows) == 1
        assert rows[0]["primitive"] == primitive
        assert rows[0]["XL"] == 101.6
        assert rows[0]["YL"] == 370.0


def test_an_unmeasured_cutout_shape_is_the_rectangle_it_was_found_as():
    rows = call("cad.cam", _ir(_feat("cutout", width_mm=20.0, height_mm=30.0)))
    assert rows[0]["primitive"] == "rectangle"


def test_an_edge_scallop_is_the_round_punch_that_cuts_it():
    """A semicircular notch reached neither the IR nor CAM before."""
    rows = call("cad.cam", _ir(_feat("semicircular_notch", diameter_mm=50.0)))
    assert rows[0]["primitive"] == "circle"
    assert rows[0]["dia"] == 50.0


def test_a_square_takes_one_side_for_both():
    rows = call("cad.cam", _ir(_feat("cutout", shape="square", width_mm=40.0)))
    assert rows[0]["XL"] == 40.0 and rows[0]["YL"] == 40.0


def test_polygons_are_given_across_corners_like_a_circle():
    for kind in ("octagon", "hexagon"):
        rows = call("cad.cam", _ir(_feat(kind, diameter_mm=25.0)))
        assert rows[0]["primitive"] == kind
        assert rows[0]["dia"] == 25.0


def test_every_pattern_in_the_palette_can_be_produced():
    got = {
        "single": _feat("hole", diameter_mm=6.0),
        "linear": _feat("hole_pattern", diameter_mm=6.0, count=4, pitch_mm=30.0),
        "grid": _feat("hole_pattern", diameter_mm=6.0, count=6, rows=2, cols=3),
        "staggered": _feat("hole_pattern", diameter_mm=6.0, count=5, staggered=True),
        "full_circular": _feat("hole_pattern", diameter_mm=6.0, count=6, pattern_class="uniform_angular"),
        "partial_circular": _feat("hole_pattern", diameter_mm=6.0, count=3, pattern_class="partial_circular"),
    }
    for want, feature in got.items():
        rows = call("cad.cam", _ir(feature))
        assert rows[0]["pattern"] == want, f"{want}: got {rows[0]['pattern']}"
    assert set(got) <= set(PATTERNS)


def test_a_circular_pattern_uses_the_angles_stage_3_measured():
    """`spatial.concentric` reads pattern_class off MEASURED gaps. A count
    of 6 does not make a pattern full-circular."""
    rows = call("cad.cam", _ir(_feat("hole_pattern", diameter_mm=6.0, count=6,
                                     pattern_class="non_uniform_angular")))
    assert rows[0]["pattern"] == "partial_circular"


def test_no_record_invents_a_field_the_dialog_has_no_box_for():
    allowed = {"primitive", "XL", "YL", "dia", "angle", "count", "pitch",
               "offsetX", "offsetY", "pattern"}
    for kind in ("hole", "slot", "cutout", "octagon", "semicircular_notch"):
        rows = call("cad.cam", _ir(_feat(kind, diameter_mm=8.0, width_mm=9.0, height_mm=4.0)))
        assert set(rows[0]) <= allowed, f"{kind} emitted {set(rows[0]) - allowed}"


def test_a_drawn_cutout_reaches_a_cam_record_end_to_end():
    """The whole chain, from pixels: measure -> mint id -> provenance index
    -> aperture skill proposes -> IR carries the mm -> CAM record.

    Every link was missing. `cutouts` had no id, `provenance` indexed only
    holes so any reference was dropped, the `slots` skill was a no-op, the
    IR carried only `diameter_mm`, and `cam` consumed five feature types.
    """
    import cv2
    import numpy as np

    from drawing_pipeline.pipeline import call as pipeline_call

    page = np.full((400, 500), 255, dtype=np.uint8)
    cv2.rectangle(page, (60, 80), (440, 330), 0, 3)
    cv2.rectangle(page, (150, 150), (250, 250), 0, 2)  # 100 px square
    ocr = ({"id": "s1", "text": "尺度 1:2", "normalized_text": "尺度 1:2",
            "bbox": (5.0, 5.0, 60.0, 20.0)},)
    out = pipeline_call("pipeline.run", "cut",
                        pages=({"gray": page, "binary": page, "ocr": ocr, "dpi": 200.0},))

    measured = tuple((out["package"]["pages"][0].get("geometry") or {}).get("cutouts") or ())
    assert measured, "the cutout must be measured"
    assert measured[0]["id"].startswith("cut"), "and it must have an id to be referenced"

    assert any(f.get("feature_type") == "cutout" for f in out["ir"]["features"])

    rows = tuple(r for r in out["cam_records"] if r["primitive"] in ("square", "rectangle"))
    cut = tuple(r for r in rows if abs(float(r["XL"]) - 25.4) < 0.5)
    assert cut
    # 100 px at 尺度 1:2, 200 dpi -> 100 / ((200/25.4)/2) = 25.4 mm
    assert abs(cut[0]["YL"] - 25.4) < 0.5
    assert cut[0]["pattern"] == "single"
