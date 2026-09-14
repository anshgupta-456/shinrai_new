"""A chain locates the holes in its own row. Two chains crossed locate nothing.

MEASURED 2026-09-13 on 452-260702-100-KS-452. Its 308 x 170 plate carries SEVEN holes:
two pairs down the sides at x = 25 and x = 283, and three along the bottom at
74 / 154 / 234. The sheet dimensions them with a chain across -- 74|80|80|74, which sums
to the width -- and two rows down, 16 and 80. Crossing those produces a tidy 3 x 2 grid
of six holes, not one of which is where the drawing draws them.

`layout_placeholder_holes_from_pitch_dims` exists to spend exactly those numbers instead
of spacing placeholders evenly along the midline, and that IS better. What it then said
about the result was not: it stamped `margin_pitch_chain`, whose contract in `ir.py` is
that the chain "LOCATES every hole in the row" -- true of one row, an assumption about a
grid, because `grid` is a Cartesian product and nothing on the drawing says there is a
hole at every intersection.

So the holes are still placed -- always emit -- and now they say they were placed:
`chain_grid` is in `LAID_OUT_POSITION_SOURCES`, which is what raises `hole_position`,
"positions were laid out, not measured from the drawing".

Measured across the corpus before changing it: `margin_pitch_chain` appeared on exactly
one of the eleven drawings, KS-452, and all six of those holes were the crossed case.
Nothing else moves.
"""
from __future__ import annotations

from factory_kernel.hole_normalize import layout_placeholder_holes_from_pitch_dims
from factory_kernel.ir import LAID_OUT_POSITION_SOURCES, parse_sketch_ir

W, H = 308.0, 145.0


def _ir(values, *, holes=6):
    """A plate whose holes have no read position, dimensioned by chains."""
    return {
        "units": "mm",
        "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": W, "height": H}],
        "features": [
            {"kind": "hole", "id": f"h{i}", "center": [W / 2, H / 2], "diameter": 13.0,
             "position_source": "midline_default"}
            for i in range(1, holes + 1)
        ],
        "dimensions": [
            {"type": "linear", "id": "w", "value": W, "target": "plate.w"},
            {"type": "linear", "id": "h", "value": H, "target": "plate.h"},
            *[{"type": "linear", "id": f"d{i}", "value": v,
               "target": f"h{(i % holes) + 1}"} for i, v in enumerate(values)],
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
    }


def _placed(out):
    return [(str(f["id"]), list(f["center"]), str(f.get("position_source") or "read"))
            for f in out["features"] if f.get("kind") == "hole"]


#: KS-452's own numbers: the chain across, and the two rows down.
CROSSED = [74.0, 80.0, 80.0, 74.0, 16.0, 80.0]


def test_chain_grid_is_a_laid_out_source() -> None:
    assert "chain_grid" in LAID_OUT_POSITION_SOURCES
    assert "margin_pitch_chain" not in LAID_OUT_POSITION_SOURCES, (
        "one chain along a row really does locate the holes in it"
    )


def test_the_literal_admits_it() -> None:
    """A position_source outside the Literal does not degrade the hole -- it fails
    validation and takes the WHOLE IR with it, so the job ships no geometry at all."""
    ir = _ir(CROSSED)
    for f in ir["features"]:
        f["position_source"] = "chain_grid"
    assert parse_sketch_ir(ir).ir is not None, "chain_grid must be in the Literal"


def test_the_crossed_grid_is_reproduced_and_declared() -> None:
    out, _ = layout_placeholder_holes_from_pitch_dims(_ir(CROSSED))
    placed = _placed(out)
    assert [p[1] for p in placed] == [
        [74.0, 49.0], [154.0, 49.0], [234.0, 49.0],
        [74.0, 129.0], [154.0, 129.0], [234.0, 129.0],
    ], "the fixture must reproduce the grid KS-452 actually shipped"
    assert {p[2] for p in placed} == {"chain_grid"}, placed


def test_a_single_row_is_not_downgraded() -> None:
    """Three holes and one chain: the row really is spaced by the drawing's numbers,
    and must not be called a lay-out just because this one is."""
    out, _ = layout_placeholder_holes_from_pitch_dims(
        _ir([74.0, 80.0, 80.0, 74.0], holes=3))
    placed = _placed(out)
    assert [p[1] for p in placed] == [[74.0, 72.5], [154.0, 72.5], [234.0, 72.5]]
    assert {p[2] for p in placed} == {"pitch_centred"}, placed
    assert "chain_grid" not in {p[2] for p in placed}


def test_the_positions_themselves_are_unchanged() -> None:
    """This changes what the reading SAYS about itself, not where it puts anything.
    Spending the chain beats spacing evenly along the midline either way."""
    out, _ = layout_placeholder_holes_from_pitch_dims(_ir(CROSSED))
    xs = {p[1][0] for p in _placed(out)}
    assert xs == {74.0, 154.0, 234.0}, xs
    assert all(p[1] != [W / 2, H / 2] for p in _placed(out)), "not left on the midline"


def test_a_laid_out_hole_reaches_the_operator() -> None:
    """`chain_grid` is only useful because something asks. `stamp_complexity_clarify`
    asks the HOLES, not a flag beside them, so any laid-out source raises it."""
    import sys
    from pathlib import Path

    vision = Path(__file__).resolve().parents[2] / "vision"
    if str(vision) not in sys.path:
        sys.path.insert(0, str(vision))
    from factory_ocr import stamp_complexity_clarify

    out, _ = layout_placeholder_holes_from_pitch_dims(_ir(CROSSED))
    stamped = stamp_complexity_clarify(out, "")
    codes = {c.get("code") for c in (stamped.get("clarify") or [])}
    assert "hole_position" in codes, codes
