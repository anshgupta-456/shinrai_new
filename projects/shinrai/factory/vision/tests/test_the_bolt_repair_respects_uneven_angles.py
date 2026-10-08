"""The OCR bolt repair does not re-lay an uneven ring as `read` either.

MEASURED 2026-09-25 on 233-260402-9654-NGN (full sweep, second pass): the pattern expansion
had refused to call the ring read (`pcd_angles_uneven`), then `repair_disk_bolts_from_ocr`
ran, laid the same 9-φ4.5 PCD56 evenly at 40°, stamped every hole `read`, and the job was
`quote_ready` again -- on a sheet whose holes are drawn 23° / 45° / 23° apart.
"""
from __future__ import annotations

from engineering_parser.cv_live import repair_disk_bolts_from_ocr
from factory_kernel.standing_notes import standing_notes


def _ring() -> dict:
    return {
        "units": "mm",
        "entities": [
            {"kind": "circle", "id": "outer", "center": [0.0, 0.0], "diameter": 61.0},
            {"kind": "circle", "id": "inner", "center": [0.0, 0.0], "diameter": 50.0},
        ],
        "dimensions": [], "features": [], "clarify": [],
        "ops": [{"kind": "extrude", "profile": "outer", "height": 1.0},
                {"kind": "extrude", "profile": "inner", "height": 1.0, "op": "cut"}],
        "metadata": {},
    }


def _holes(ir: dict) -> list[dict]:
    return [f for f in ir["features"] if f.get("kind") == "hole"]


def test_an_uneven_ring_is_not_repaired_into_a_read_one() -> None:
    text = "9-φ4.5 PCD56\n23° 45° 23° 23°\n(360° / 9 = 40°, but drawing shows 45° spacing)\n"
    out, meta = repair_disk_bolts_from_ocr(_ring(), text, part_family="disk")
    assert meta.get("ocr_bolt_repair")
    assert len(_holes(out)) == 9
    assert {h["position_source"] for h in _holes(out)} == {"callout_layout"}
    assert meta["pcd_angles_uneven"]["stated"][:2] == [23.0, 45.0]
    assert "hole_position" in [n["code"] for n in standing_notes(out)]


def test_an_even_ring_is_still_read() -> None:
    out, meta = repair_disk_bolts_from_ocr(_ring(), "9-φ4.5 PCD56\n", part_family="disk")
    assert meta.get("ocr_bolt_repair")
    assert {h["position_source"] for h in _holes(out)} == {"read"}
