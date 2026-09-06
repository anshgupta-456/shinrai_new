"""A bolt circle's start angle comes from the span the sheet prints, not from a default.

MEASURED 2026-09-07, easy_drawing_1 sheet 1/6: the vision model read "4-M8 P.C.D85" off
an 80 x 80 flange exactly right and supplied its default start_angle of 0. At 0 degrees
those holes land at x = +/-42.5 on a plate 40 wide, so the whole pattern was refused as
`bolt_circle_outside` and the part shipped with no holes at all. At 45 degrees they land
at +/-30.05 -- and the sheet prints 60.1 twice, which is that span.
"""
from __future__ import annotations

from factory_kernel.hole_pattern import expand_pattern_features


def _flange(start_angle: float, dims: list[dict]) -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0],
                      "width": 80, "height": 80}],
        "dimensions": dims,
        "features": [{
            "kind": "feature", "id": "bc1", "feature_type": "bolt_circle",
            "params": {"pcd": 85, "count": 4, "hole_dia": 8, "start_angle": start_angle},
        }],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 8}],
    }


def test_the_printed_span_supplies_the_angle() -> None:
    out, notes = expand_pattern_features(
        _flange(0, [{"type": "linear", "id": "d2", "value": 60.1, "target": "p2"}])
    )
    holes = [f for f in out["features"] if f.get("kind") == "hole"]
    assert len(holes) == 4, notes
    xs = sorted(round(h["center"][0], 2) for h in holes)
    ys = sorted(round(h["center"][1], 2) for h in holes)
    assert xs == [9.95, 9.95, 70.05, 70.05], xs
    assert ys == [9.95, 9.95, 70.05, 70.05], ys
    assert any("start_angle=45_from_span_60.1" in n for n in notes), notes


def test_without_a_corroborating_dimension_the_pattern_is_still_refused() -> None:
    """No printed span means the rotation would be OURS. Refuse rather than invent one."""
    out, notes = expand_pattern_features(
        _flange(0, [{"type": "linear", "id": "d1", "value": 62.0, "target": "p1"}])
    )
    assert [f for f in out["features"] if f.get("kind") == "hole"] == []
    assert any("bolt_circle_outside" in n for n in notes), notes


def test_a_circle_that_already_fits_is_not_rotated() -> None:
    ir = _flange(0, [{"type": "linear", "id": "d2", "value": 60.1, "target": "p2"}])
    ir["features"][0]["params"]["pcd"] = 50
    out, notes = expand_pattern_features(ir)
    holes = [f for f in out["features"] if f.get("kind") == "hole"]
    assert len(holes) == 4, notes
    assert sorted(round(h["center"][0], 2) for h in holes) == [15.0, 40.0, 40.0, 65.0]
    assert not any("start_angle=" in n for n in notes), notes
