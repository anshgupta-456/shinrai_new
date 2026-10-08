"""A bend repair that could not read the legs does not build an L.

MEASURED 2026-09-24 on 143-260302-5738-NGN page 2, the angle ㉚ (SUS304 t2.0, 30 wide,
94 tall, a 20 mm flange, 2-φ3 and 2-φ4.5). The vision model read it as a 30 x 94 plate
with three holes. The L-profile repair then found no legs -- the doc lane's two numbered
sections are two VIEWS of that one part, the bent one holds only the hole callouts --
and the constraint graph took the two largest numbers left in the text, the drill sizes
`3mm` and `4.5mm`. The part became a 4.5 x 3 section extruded 40, its three holes were
deleted, and the repair was accepted because it verified better.
"""
from __future__ import annotations

from factory_kernel.cad_j_repair import _infer_bend_meta_from_ocr, _repair_bend_to_l_profile

#: The page-2 crop's text, trimmed to what reproduces the fault: a doc-lane description
#: split into numbered view sections, a `## Notes` heading, the hole callouts written
#: with `mm`, and the sheet's own word for the part (アングル).
PAGE_2_ANGLE = """\
### 1. Main Body (Right View)
*   **Overall Height:** 94
*   **Overall Width:** 30
*   **Center-to-Center Vertical Spacing (Top 2 holes):** 34

### 2. Side Profile (Left View)
*   **Total Width:** 20
*   **Flange Width:** 8

## Notes
*   `2-3 キリ` = 2 holes, 3mm drill.
*   `2-4.5 キリ` = 2 holes, 4.5mm drill.

[sheet notes]
SUS304 L-2.0 2B アンプ固定アングル 熊谷理機工業株式会社
"""


def _flat_angle() -> dict:
    """What the vision model read: the angle as a flat 30 x 94 blank with three holes."""
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 30.0, "height": 94.0}],
        "dimensions": [],
        "features": [
            {"kind": "hole", "id": "h1", "center": [7.0, 5.0], "diameter": 3.0},
            {"kind": "hole", "id": "h2", "center": [7.0, 39.0], "diameter": 3.0},
            {"kind": "hole", "id": "h3", "center": [23.0, 90.0], "diameter": 4.5},
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 2.0}],
        "metadata": {"ocr_text": PAGE_2_ANGLE},
    }


def test_the_legs_were_not_read() -> None:
    assert _infer_bend_meta_from_ocr(PAGE_2_ANGLE) is None


def test_no_l_is_built_from_the_drill_sizes() -> None:
    assert _repair_bend_to_l_profile(_flat_angle(), PAGE_2_ANGLE) is None


def test_an_l_whose_legs_are_read_is_still_built() -> None:
    """The decline is for unread legs only: a sheet that states them is still formed."""
    text = "t2.0 L曲げ\nOverall Length: 94 mm\nOverall Height: 20 mm\n2-3キリ\n"
    out = _repair_bend_to_l_profile(_flat_angle(), text)
    assert out is not None
    bend = next(o for o in out["ops"] if o.get("kind") == "sheet_bend")
    assert (bend["leg_a"], bend["leg_b"]) == (94.0, 20.0)
