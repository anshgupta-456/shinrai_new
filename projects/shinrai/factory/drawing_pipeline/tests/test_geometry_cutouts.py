"""§6.5 R6 — a rectangular aperture is its own primitive, never a diameter."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry import FUNCTIONS, call
from drawing_pipeline.geometry.cutouts import measure

PLATE = ((40, 50), (160, 150))


def _sheet(with_cutout=True, with_circle=True):
    import cv2

    page = np.full((200, 220), 255, np.uint8)
    cv2.rectangle(page, PLATE[0], PLATE[1], 0, 3)
    {True: lambda: cv2.rectangle(page, (70, 80), (110, 120), 0, 2), False: lambda: None}[with_cutout]()
    {True: lambda: cv2.circle(page, (135, 100), 12, 0, 2), False: lambda: None}[with_circle]()
    return page


def _plate_outline():
    x0, y0 = PLATE[0]
    x1, y1 = PLATE[1]
    return {"points": ((x0, y0), (x1, y0), (x1, y1), (x0, y1))}


def test_the_module_is_a_named_function():
    assert "cutouts.measure" in FUNCTIONS
    assert call("cutouts.measure") == ()


def test_a_square_cutout_is_found_with_xl_and_yl_not_a_diameter():
    found = measure(_sheet(), outline=_plate_outline())
    assert len(found) == 1
    cut = found[0]
    assert cut["kind"] == "cutout"
    assert cut["shape"] == "square"
    assert abs(cut["center"][0] - 90.0) < 2.0
    assert abs(cut["center"][1] - 100.0) < 2.0
    assert abs(cut["width_px"] - 40.0) < 3.0
    assert abs(cut["height_px"] - 40.0) < 3.0
    assert "diameter_mm" not in cut
    assert "radius_px" not in cut


def test_the_plates_own_ring_is_never_reported_as_a_cutout():
    """It measures fill 0.999 with four corners — identical to a cutout by
    every shape test. Containment is what separates them. Remove the area
    fraction and this goes red with the plate in the list."""
    found = measure(_sheet(with_cutout=False, with_circle=False), outline=_plate_outline())
    assert found == ()


def test_a_drawn_circle_is_not_a_rectangle():
    """pi/4 = 0.785 sits below the fill floor by construction."""
    found = measure(_sheet(with_cutout=False), outline=_plate_outline())
    assert found == ()


def test_a_rectangular_cutout_reports_both_sides():
    import cv2

    page = np.full((200, 220), 255, np.uint8)
    cv2.rectangle(page, PLATE[0], PLATE[1], 0, 3)
    cv2.rectangle(page, (60, 85), (140, 115), 0, 2)
    found = measure(page, outline=_plate_outline())
    assert len(found) == 1
    assert found[0]["shape"] == "rectangle"
    sides = sorted((found[0]["width_px"], found[0]["height_px"]))
    assert abs(sides[0] - 30.0) < 3.0
    assert abs(sides[1] - 80.0) < 3.0


def test_absence_is_an_empty_set_never_a_guess():
    assert measure(None, outline=_plate_outline()) == ()
    assert measure(_sheet(), outline=None) == ()
    assert measure(_sheet(), outline={"points": ()}) == ()
