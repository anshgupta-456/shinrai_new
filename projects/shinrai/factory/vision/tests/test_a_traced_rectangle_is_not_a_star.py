"""A contour is a shape; the number of vertices it is traced with is not.

MEASURED 2026-09-11 on RK01-00-002. The plate is a plain 38 x 80 rounded rectangle, but
its centreline, its witness lines and a leader all touch its edge, so the tracer darts
inward at each contact and back out again: 28 vertices, and `is_rectangular` -- which
demanded exactly four -- said no. The polygon path then modelled the part as a 28-sided
star whose arms reach the middle of the plate, and its own holes were reported as
falling outside it.

The shape never stopped being a rectangle. It filled 0.915 of its bounding box the whole
time. So rectangularity is decided by FILL, and a contour with more corners than a blank
plausibly has is not offered as a profile at all.
"""
from __future__ import annotations

from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

from engineering_parser.geometry_cv import (  # noqa: E402
    PROFILE_MAX_CORNERS,
    detect_part_outline,
)

W, H = 1200, 900


def _page(tmp: Path, draw, name: str) -> Path:
    img = np.full((H, W), 255, np.uint8)
    draw(img)
    out = tmp / name
    cv2.imwrite(str(out), img)
    return out


def _plate_with_lines_touching_it(img) -> None:
    """A rectangle whose edge is nibbled inward, as a traced drawing's is.

    Reproduces what was MEASURED on the real sheet rather than a guess at its cause:
    the plate's bounding box is exactly the plate, the shape fills most of it, and the
    boundary carries inward spurs where centrelines and leaders meet it.
    """
    x0, y0, x1, y1 = 500, 240, 700, 660
    cv2.rectangle(img, (x0, y0), (x1, y1), 0, 3)
    mid_x, mid_y = (x0 + x1) // 2, (y0 + y1) // 2
    # spurs reaching in from each edge -- they never leave the plate, so the bounding
    # box is unchanged and only the traced outline is affected
    cv2.line(img, (mid_x, y0), (mid_x, y0 + 120), 0, 1)
    cv2.line(img, (mid_x, y1), (mid_x, y1 - 120), 0, 1)
    cv2.line(img, (x0, mid_y), (x0 + 90, mid_y), 0, 1)
    cv2.line(img, (x1, mid_y), (x1 - 90, mid_y), 0, 1)
    cv2.line(img, (x0, y0 + 80), (x0 + 70, y0 + 80), 0, 1)
    cv2.line(img, (x1, y1 - 80), (x1 - 70, y1 - 80), 0, 1)


def _real_l_shape(img) -> None:
    pts = np.array([[500, 240], [700, 240], [700, 460], [620, 460],
                    [620, 660], [500, 660]], np.int32)
    cv2.polylines(img, [pts], True, 0, 3)
    cv2.line(img, (600, 170), (600, 730), 0, 1)      # a centreline crossing it too


def test_a_rectangle_touched_by_drawing_lines_is_still_a_rectangle(tmp_path: Path) -> None:
    page = _page(tmp_path, _plate_with_lines_touching_it, "plate.png")
    outline, _rej, _notes = detect_part_outline(page, expect_aspect=200 / 420)
    assert outline is not None
    assert outline.is_rectangular, (
        "a %.3f-filled box with %d traced corners was called non-rectangular"
        % (outline.area_frac, outline.corner_count)
    )


def test_a_real_l_shape_is_still_a_polygon(tmp_path: Path) -> None:
    """The fill rule must not cost the profile lane the parts it exists for."""
    page = _page(tmp_path, _real_l_shape, "l.png")
    outline, _rej, _notes = detect_part_outline(page, expect_aspect=200 / 420)
    assert outline is not None
    assert not outline.is_rectangular, "an L filled its bounding box?"


def test_the_profile_lane_refuses_an_implausible_corner_count() -> None:
    """A blank does not have thirty corners; a contour that does is tracing ink."""
    assert PROFILE_MAX_CORNERS <= 24
    assert PROFILE_MAX_CORNERS >= 8, "an L, a T and a two-notch blank must still fit"
