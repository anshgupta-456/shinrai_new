"""§11 — a number that reaches the IR says where it came from.

The rank is the whole point of the evidence lanes: `operator 6 ›
ocr_callout = vlm = ink_span 5 › ocr_positioned = cv 4 › constraint_graph 3
› guess 1`. `wire._measured` states the consequence of dropping it —

    "a span on the outline's edges is `ink_span`, a number beside the edge
     is `ocr_positioned`, and a job record that calls them the same thing
     cannot be read back"

— and then `ir.features.CARRIED`, the allowlist every un-repaired feature
passes through, did not carry the field. `cad/repair.py` writes `params`
DIRECTLY, so a REPAIRED part stamped its source and `test_pipeline` asserted
it, while every part that needed no repair silently lost it. MEASURED on the
2026-09-22 corpus rerun: both drawings shipped `extent_source: [None]`
beside a real extent.
"""
from __future__ import annotations

from drawing_pipeline.ir.features import features


def _package(**extra):
    return {
        "pages": (
            {
                "page_id": "page-01",
                "geometry": {
                    "outlines": (
                        {
                            "id": "outline_1",
                            "bbox": (0.0, 0.0, 200.0, 160.0),
                            "width_mm": 72.0,
                            "height_mm": 54.0,
                            **extra,
                        },
                    )
                },
            },
        )
    }


def _outline(built):
    return next(f for f in built if f.get("feature_type") == "outline")


def _feature():
    return ({"feature_type": "outline", "id": "f1", "geometry_refs": ("outline_1",)},)


def test_the_extent_says_which_lane_measured_it():
    """Drop `("extent_source", "extent_source")` from `CARRIED` and this
    goes red — which is what the corpus rerun found the hard way."""
    built = features(_package(extent_source="ink_span"), features=_feature())
    params = _outline(built)["params"]
    assert params["width_mm"] == 72.0
    assert params["height_mm"] == 54.0
    assert params["extent_source"] == "ink_span"


def test_the_two_extent_lanes_are_told_apart_in_the_record():
    """`ink_span` is rank 5 (a dimension line named the axis) and `cv` is
    rank 4 (the outline's own pixels over a resolved scale). A record that
    cannot separate them cannot be read back."""
    measured = _outline(features(_package(extent_source="ink_span"), features=_feature()))
    pixels = _outline(features(_package(extent_source="cv"), features=_feature()))
    assert measured["params"]["extent_source"] == "ink_span"
    assert pixels["params"]["extent_source"] == "cv"


def test_an_extent_with_no_recorded_lane_stamps_nothing():
    """Absence stays absence. `_params` emits a key only when some row
    carries it, so a page whose extent resolved through neither lane must
    not acquire a source it never had."""
    params = _outline(features(_package(), features=_feature()))["params"]
    assert "extent_source" not in params
    assert params["width_mm"] == 72.0
