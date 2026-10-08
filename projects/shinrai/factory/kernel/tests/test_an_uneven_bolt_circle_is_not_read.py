"""A bolt circle whose stated angles are not an even ring is not laid out as `read`.

MEASURED 2026-09-25 on 233-260402-9654-NGN (full-corpus sweep): `9-φ4.5 PCD56` on a Ø61 /
Ø50 ring, the holes drawn 23° / 45° / 23° / 23° apart. The pattern was expanded at an even
40°, labelled `read` because the printed count and P.C.D. matched, and the job shipped
`quote_ready` with most holes in the wrong place.
"""
from __future__ import annotations

from factory_kernel.hole_pattern import _angles_contradict_even_spacing, expand_pattern_features
from factory_kernel.standing_notes import standing_notes


def _ring(start_angle: float = 0.0) -> dict:
    return {
        "units": "mm",
        "entities": [
            {"kind": "circle", "id": "outer", "center": [0.0, 0.0], "diameter": 61.0},
            {"kind": "circle", "id": "inner", "center": [0.0, 0.0], "diameter": 50.0},
        ],
        "dimensions": [],
        "features": [{"kind": "feature", "id": "holes", "feature_type": "bolt_circle",
                      "center": [0.0, 0.0], "status": "proposed", "source": "vlm",
                      "params": {"pcd": 56, "count": 9, "hole_dia": 4.5, "start_angle": start_angle}}],
        "ops": [{"kind": "extrude", "profile": "outer", "height": 1.0},
                {"kind": "extrude", "profile": "inner", "height": 1.0, "op": "cut"}],
        "metadata": {},
    }


_UNEVEN = ("9-φ4.5 PCD56\n- **Angular Spacing:** 45° between adjacent holes "
           "(360° / 9 = 40°, but drawing shows 45° spacing with 23° offset from vertical)\n"
           "23° 45° 23° 23°\n")


def _holes(ir: dict) -> list[dict]:
    return [f for f in ir["features"] if f.get("kind") == "hole"]


def test_stated_angles_that_an_even_ring_cannot_have_are_found() -> None:
    assert _angles_contradict_even_spacing(_UNEVEN, 9) == [23.0, 45.0]


def test_an_uneven_ring_is_laid_out_not_read() -> None:
    out, notes = expand_pattern_features(_ring(), ocr_text=_UNEVEN)
    holes = _holes(out)
    assert len(holes) == 9
    assert {h["position_source"] for h in holes} == {"callout_layout"}
    assert out["metadata"]["pcd_angles_uneven"]["stated"] == [23.0, 45.0]
    assert "hole_position" in [n["code"] for n in standing_notes(out)]


def test_an_even_ring_is_still_read() -> None:
    out, _ = expand_pattern_features(_ring(), ocr_text="9-φ4.5 PCD56\n40° pitch\n")
    assert {h["position_source"] for h in _holes(out)} == {"read"}


def test_a_single_start_offset_is_not_unevenness() -> None:
    assert _angles_contradict_even_spacing("4-φ9 P.C.D.85  45°", 4) == []
