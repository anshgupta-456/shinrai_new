"""The part is the largest body drawn; a bore is never bigger than its part.

MEASURED 2026-09-12 on an 80 x 80 flange. `_profile_extent_mm` asked for circles first
and answered with the largest one -- which on that sheet is the Ø12 centre bore, its
only circle entity. The CV lane was then told the part is 12 x 12 mm, and it placed and
sized every hole against that: eight holes of Ø0.65..1.30 at 1.4..10.8 mm, on a plate
whose own dimensions say 80.

The rule reads every kind and takes the largest envelope, so a disk still answers its
OD and a plate its W x H -- it is about SIZE, never about which kind of body is
allowed to be the part.
"""
from __future__ import annotations

from engineering_parser.cv_live import _profile_extent_mm

FLANGE = {
    "entities": [
        {"kind": "path", "id": "outline", "start": [0.0, 0.0], "closed": True,
         "segments": [{"kind": "line", "to": [80.0, 0.0]}, {"kind": "line", "to": [80.0, 80.0]},
                      {"kind": "line", "to": [0.0, 80.0]}, {"kind": "line", "to": [0.0, 0.0]}]},
        {"kind": "circle", "id": "circle_center", "center": [40.0, 40.0], "diameter": 12.0},
    ]
}


def test_the_bore_does_not_become_the_part() -> None:
    assert _profile_extent_mm(FLANGE) == (80.0, 80.0)


def test_a_disk_still_answers_its_outer_diameter() -> None:
    disk = {"entities": [{"kind": "circle", "id": "od", "diameter": 120.0},
                         {"kind": "circle", "id": "bore", "diameter": 9.0}]}
    assert _profile_extent_mm(disk) == (120.0, 120.0)


def test_a_plate_answers_its_width_and_height() -> None:
    plate = {"entities": [{"kind": "rect", "id": "p", "width": 306.0, "height": 50.0}]}
    assert _profile_extent_mm(plate) == (306.0, 50.0)


def test_a_disk_larger_than_its_plate_still_wins() -> None:
    """Largest wins on AREA, whatever the kinds are."""
    both = {"entities": [{"kind": "rect", "id": "tab", "width": 20.0, "height": 10.0},
                         {"kind": "circle", "id": "od", "diameter": 100.0}]}
    assert _profile_extent_mm(both) == (100.0, 100.0)


def test_a_polygon_profile_answers_its_span() -> None:
    poly = {"entities": [{"kind": "polygon", "id": "prof",
                          "points": [[0.0, 0.0], [150.0, 0.0], [150.0, 60.0], [0.0, 60.0]]}]}
    assert _profile_extent_mm(poly) == (150.0, 60.0)


def test_nothing_drawn_is_no_extent() -> None:
    assert _profile_extent_mm({"entities": []}) == (None, None)
    assert _profile_extent_mm({"entities": [{"kind": "circle", "id": "c", "diameter": 0.0}]}) == (None, None)
