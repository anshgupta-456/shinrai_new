"""Every hole of a single flat part is drilled where the drawing puts it, not offset by the hole before it.

MEASURED 2026-11-26 on the box's CadQuery 2.4 (td-compile): `part.faces('>Z').workplane()` starts at the PREVIOUS
workplane's origin, and after the first `.center(...).hole()` that is the first hole's centre. So the generated
script drilled hole 2 at hole 1 + hole 2's offset, and so on: a 100 × 50 × 5 plate with Ø10 at x = 20, 50, 80
built as 24,214.6 mm³ (two holes, one in the wrong place) instead of 23,821.9; a Ø100 disk with four Ø8 lost one;
normaldrawing_2 ①'s three Ø8.2 cut one. Every single-part plate with more than one top-face hole had a STEP with
holes missing or misplaced (joined documents cut theirs at absolute positions and were right). With the top face's
workplane fixed at the drawing's origin, all three built exactly (23,821.9 / 30,611.7 / 18,592.9 mm³).

CadQuery is not in this test environment, so the script is checked for the property that decides it: every
top-face workplane is pinned to the drawing's origin and every position on it is absolute.
"""
from __future__ import annotations

import re

from factory_kernel.emit_cadquery import TOP_FACE, emit_cadquery
from factory_kernel.ir import parse_sketch_ir


def _plate(kind: str) -> dict:
    if kind == "rect":
        ent = {"kind": "rect", "id": "plate", "corner": [10, 5], "width": 100, "height": 50}
    elif kind == "circle":
        ent = {"kind": "circle", "id": "plate", "center": [50, 50], "diameter": 100}
    else:
        ent = {"kind": "polygon", "id": "plate", "points": [[90, 110], [0, 110], [0, 0], [110, 0], [110, 90]]}
    return {
        "units": "mm", "view": "front", "entities": [ent],
        "features": [{"kind": "hole", "id": f"h{i}", "center": [x, y], "diameter": 8}
                     for i, (x, y) in enumerate(((30, 30), (60, 40), (80, 20)))]
        + [{"kind": "feature", "id": "cs1", "feature_type": "countersink", "center": [40, 20],
            "params": {"thru_dia": 5, "csk_dia": 10, "csk_angle": 90}}],
        "dimensions": [], "ops": [{"kind": "extrude", "profile": "plate", "height": 4, "op": "add"}],
    }


def _script(kind: str) -> str:
    v = parse_sketch_ir(_plate(kind))
    assert v.ir is not None, v.errors
    return emit_cadquery(v.ir)


def test_the_top_face_is_pinned_to_the_drawing_s_origin() -> None:
    assert TOP_FACE == "faces('>Z').workplane(centerOption='ProjectedOrigin', origin=(0, 0, 0))"


def test_no_top_face_workplane_carries_the_last_hole_s_origin() -> None:
    for kind in ("rect", "circle", "polygon"):
        src = _script(kind)
        drills = [line for line in src.splitlines() if "faces('>Z')" in line and ".workplane(" in line]
        assert len(drills) >= 3, (kind, drills)
        assert all(TOP_FACE in line for line in drills), (kind, drills)


def test_every_hole_is_placed_at_its_own_drawn_position() -> None:
    for kind in ("rect", "circle", "polygon"):
        src = _script(kind)
        centres = re.findall(r"\.center\((\w+) - \((\w+)\), (\w+) - \((\w+)\)\)\.hole", src)
        assert len(centres) == 3, (kind, src)
        assert all(px == "0" and py == "0" for _cx, px, _cy, py in centres), (kind, centres)
