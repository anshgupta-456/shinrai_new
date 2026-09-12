"""Rebuilding an outline from the sheet means the corners too, not just the overall.

MEASURED 2026-09-12 on the 80 x 80 x 8 flange. Its sheet says `Corner Radius: R5 (all
four corners)`. Its traced outline crossed itself, so the repair rebuilt it from the
stated overall — as a plain rectangle, because that is all the rebuild knew how to make.
A blank the drawing draws rounded shipped with four sharp corners, and the only honest
thing left to do was block the quote and say the radii were missing.

The radius is on the sheet. Reading it and building the rounded profile is strictly
better than reporting its absence: `corner_radius_mm` takes it, and the rebuild emits a
path — four lines and four arcs — instead of a rect.

What that costs is that the outline stops being a RectEntity, and three checks quietly
assumed the outline was one: the extent check (`outline.w` on a path), the
holes-inside-the-plate count (neither rect nor disk, so every hole counted as outside),
and the tolerance lookup (only rects could answer `.w`/`.h`). All three now treat a path
outline as the outline it is — none of that was specific to this drawing, it was simply
unreachable while every rebuilt profile was a rectangle.

The `outline_rebuilt` gate stays, downgraded to a warning when the stated radius IS
modelled: the trace still failed and an unread notch would still be absent, but a part
whose every stated outline feature is in the solid should not be blocked from a quote.
"""
from __future__ import annotations

import copy

import pytest

from factory_kernel.cad_j_repair import repair_ir_from_verify
from factory_kernel.hole_normalize import holes_off_plate_count
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.merge import corner_radius_mm
from factory_kernel.paths import path_extent
from factory_kernel.resolve import resolve
from factory_kernel.verify import verify_sketch_ir

#: The self-crossing loop the vision lane emitted, verbatim.
SEG = [
    {"kind": "line", "to": [80.0, 0.0]},
    {"kind": "arc", "to": [80.0, 40.0], "radius": 5.0, "sweep": "ccw", "large": False},
    {"kind": "line", "to": [62.0, 40.0]}, {"kind": "line", "to": [62.0, 60.1]},
    {"kind": "arc", "to": [80.0, 60.1], "radius": 5.0, "sweep": "cw", "large": False},
    {"kind": "line", "to": [80.0, 80.0]},
    {"kind": "arc", "to": [62.0, 80.0], "radius": 5.0, "sweep": "ccw", "large": False},
    {"kind": "line", "to": [62.0, 60.1]}, {"kind": "line", "to": [62.0, 40.0]},
    {"kind": "arc", "to": [80.0, 40.0], "radius": 5.0, "sweep": "cw", "large": False},
    {"kind": "line", "to": [80.0, 0.0]},
]
HOLES = [([9.1, 9.4], 8.0), ([9.1, 19.7], 5.0), ([9.1, 60.1], 5.0), ([9.1, 70.1], 8.0),
         ([69.9, 9.4], 8.0), ([70.4, 70.1], 8.0), ([70.7, 19.7], 5.0), ([71.7, 60.1], 5.0)]
WITH_R5 = "80 x 80  **Corner Radius:** R5 (all four corners).  t8 SUS304 4-M8タップ 4-M5タップ"
NO_RADIUS = "80 x 80  t8 SUS304 4-M8タップ 4-M5タップ"


def _source(ocr):
    return {
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "path", "id": "outline", "start": [0.0, 0.0],
                      "closed": True, "segments": copy.deepcopy(SEG)}],
        "features": [{"kind": "hole", "id": f"h{i}", "center": list(c), "diameter": d}
                     for i, (c, d) in enumerate(HOLES)],
        "dimensions": [{"type": "linear", "id": "w", "value": 80.0, "target": "outline.w",
                        "source": "vlm"},
                       {"type": "linear", "id": "h", "value": 80.0, "target": "outline.h",
                        "source": "vlm"}],
        "ops": [{"kind": "extrude", "profile": "outline", "height": 8.0}],
        "clarify": [], "metadata": {"ocr_text": ocr},
    }


def _repaired(ocr):
    return repair_ir_from_verify(_source(ocr), ocr, max_rounds=3)


# ── the reader ─────────────────────────────────────────────────────────────────────

def test_the_sheet_states_the_corner_radius() -> None:
    assert corner_radius_mm(WITH_R5, 80.0) == 5.0


@pytest.mark.parametrize("text,short", [
    ("R5 somewhere on the sheet", 80.0),     # no corner word: could be any fillet
    ("Corner Radius: R30", 80.0),            # too big to be a corner of an 80 mm part
    ("80 x 80 t8", 80.0),                    # states none
])
def test_what_is_not_a_corner_radius(text: str, short: float) -> None:
    assert corner_radius_mm(text, short) is None


# ── the rebuild ────────────────────────────────────────────────────────────────────

def test_the_rebuilt_outline_is_rounded() -> None:
    ent = _repaired(WITH_R5)["entities"][0]
    assert ent["kind"] == "path"
    segs = ent["segments"]
    assert len(segs) == 8 and sum(1 for s in segs if s["kind"] == "arc") == 4
    assert all(s["radius"] == 5.0 for s in segs if s["kind"] == "arc")


def test_the_rounded_outline_still_measures_what_the_sheet_says() -> None:
    parsed = parse_sketch_ir(_repaired(WITH_R5))
    assert parsed.ir is not None, parsed.errors
    assert path_extent(parsed.ir.entities[0]) == (0.0, 0.0, 80.0, 80.0)


def test_without_a_stated_radius_it_stays_a_rectangle() -> None:
    """No radius read means none invented — a guessed fillet is not a kindness."""
    ent = _repaired(NO_RADIUS)["entities"][0]
    assert ent["kind"] == "rect" and ent["width"] == 80.0


# ── what the shape change would otherwise have broken ─────────────────────────────

def test_the_holes_are_inside_the_rounded_plate() -> None:
    """Neither rect nor disk used to mean "every hole is off the plate"."""
    assert holes_off_plate_count(_repaired(WITH_R5)) == 0


def test_a_hole_overlapping_a_rounded_corner_is_still_refused() -> None:
    """The leniency has a limit: the corner is cut away, so a hole in it is outside."""
    ir = _repaired(WITH_R5)
    ir["features"].append({"kind": "hole", "id": "hx", "center": [1.0, 1.0], "diameter": 4.0})
    assert holes_off_plate_count(ir) == 1


def test_the_outline_dimensions_resolve_against_the_path() -> None:
    parsed = parse_sketch_ir(_repaired(WITH_R5))
    assert parsed.ir is not None
    model = resolve(parsed.ir)
    assert any(p.id == "outline" and len(p.points) > 8 for p in model.paths)


# ── the gate ───────────────────────────────────────────────────────────────────────

def test_the_flange_is_quote_ready_with_its_corners_modelled() -> None:
    parsed = parse_sketch_ir(_repaired(WITH_R5))
    assert parsed.ir is not None, parsed.errors
    report = verify_sketch_ir(parsed.ir, ocr_text=WITH_R5)
    sev = {i.code: i.severity for i in report.issues}
    assert report.ok is True, sev
    assert sev.get("outline_rebuilt") == "warn", "still said, no longer blocking"
    assert "dimension_mismatch" not in sev and "holes_off_plate" not in sev


def test_a_rebuild_that_kept_nothing_still_blocks() -> None:
    parsed = parse_sketch_ir(_repaired(NO_RADIUS))
    assert parsed.ir is not None, parsed.errors
    report = verify_sketch_ir(parsed.ir, ocr_text=NO_RADIUS)
    assert {i.code: i.severity for i in report.issues}.get("outline_rebuilt") == "error"
