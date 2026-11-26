"""normaldrawing_2 part ① (2026-11-26): a notched plate the model traced became a 70 mm disk.

Read from a crop of its own, the model saw the plate's notch and chamfer and answered a `path` -- a better reading
than the whole page's rectangle. The OCR read the handwritten chain `20 | 70 | 20` as `2O     70    20`, and the
parser took `O 70` for Ø70. One φ over 50 mm "promotes" the part to a disk unless a READ rectangle stands against it;
nothing stood against it for a path, so the traced outline was replaced by a circle.
"""
from __future__ import annotations

from factory_kernel.merge import merge_sketch_ir, parse_ocr_dimensions

#: The crop's own OCR, as ingest returned it (2026-11-26).
CROP_OCR = "\n".join([
    "   2O     70    20", "", "20  CAR5 5$827  R5    20", "      +3",
    "79    20 30   20      25  70", "      0", "", "11        1.6 x 20x2  te5    20", "", "11      79      20",
])


def _payload(text):
    return {"chunks": [{"content": text}], "regions": []}


def _traced(kind="path"):
    pts = [[0, 0], [11, 0], [11, 11], [90, 11], [90, 81], [110, 81], [110, 101], [90, 101], [90, 121], [0, 121]]
    if kind == "path":
        ent = {"kind": "path", "id": "outline", "start": [0, 0], "closed": True,
               "segments": [{"kind": "line", "to": p} for p in pts[1:] + [[0, 0]]]}
    else:
        ent = {"kind": "polygon", "id": "outline", "points": pts}
    return {"schema_version": 2, "units": "mm", "view": "front", "entities": [ent],
            "dimensions": [], "features": [],
            "ops": [{"kind": "extrude", "profile": "outline", "height": 1.6, "op": "add"}]}


def _kinds(merged):
    return [e["kind"] for e in merged["entities"]]


def test_the_crop_s_ocr_does_read_a_diameter_of_70() -> None:
    """The premise: the misread is real, so the guard below is what keeps the outline."""
    assert 70.0 in {d.value for d in parse_ocr_dimensions(CROP_OCR) if d.kind == "diameter"}


def test_a_traced_path_keeps_its_shape_against_one_large_phi() -> None:
    merged = merge_sketch_ir(_traced("path"), _payload(CROP_OCR), extent_source="vlm")
    assert _kinds(merged) == ["path"], _kinds(merged)
    assert all(e.get("profile") != "disk" for e in merged["ops"])


def test_a_traced_polygon_keeps_its_shape_against_one_large_phi() -> None:
    merged = merge_sketch_ir(_traced("polygon"), _payload("300 x 120\nφ250"))
    assert _kinds(merged) == ["polygon"], _kinds(merged)
