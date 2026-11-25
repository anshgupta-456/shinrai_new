"""A plate the model could not read is still read from what the page draws: hole marks and the arc.

MEASURED 2026-10-24 on a photographed saddle (1150 x 550, a R551 cut-out, six holes): the model placed
no holes, the stack that places the arc is rotated text the OCR misses, and the printed hole symbol is
not drawn to the hole's diameter. The page still draws small round marks with a solid centre dot, and
the arc itself -- twice, as two concentric circles (the cut and a thinner reference).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from engineering_parser.arc_from_ink import find_arc_cut  # noqa: E402
from engineering_parser.drawn_rings import find_hole_marks  # noqa: E402
from engineering_parser.ink_frame import InkFrame  # noqa: E402

SCALE, TX, TY = 3.0, 100.0, 1000.0            # px per mm; plate bottom-left at (100, 1000)
W_MM, H_MM = 400.0, 300.0
FRAME = InkFrame(scale=SCALE, tx=TX, ty=TY, fit=0.0, source="face", edges=(1.0, 1.0, 1.0, 1.0))


def _px(x_mm: float, y_mm: float) -> tuple[int, int]:
    return int(round(TX + SCALE * x_mm)), int(round(TY - SCALE * y_mm))


def _blank() -> "np.ndarray":
    page = np.full((1150, 1450), 255, dtype=np.uint8)
    cv2.rectangle(page, _px(0, H_MM), _px(W_MM, 0), 0, 6)
    return page


def _mark(page, x_mm: float, y_mm: float, *, dot: bool = True) -> None:
    c = _px(x_mm, y_mm)
    cv2.circle(page, c, 14, 0, 3)
    if dot:
        cv2.circle(page, c, 4, 0, -1)


def _arc(page, cx_mm: float, cy_mm: float, r_mm: float, thickness: int) -> None:
    layer = np.full_like(page, 255)
    cv2.circle(layer, _px(cx_mm, cy_mm), int(round(r_mm * SCALE)), 0, thickness)
    x0, y0 = _px(0, H_MM)
    x1, y1 = _px(W_MM, 0)
    page[y0:y1, x0:x1] = np.minimum(page[y0:y1, x0:x1], layer[y0:y1, x0:x1])


def _save(tmp_path: Path, page, name: str = "p.png") -> Path:
    out = tmp_path / name
    cv2.imwrite(str(out), page)
    return out


def test_printed_hole_marks_are_found_where_they_are_drawn(tmp_path):
    page = _blank()
    wanted = [(60.0, 50.0), (200.0, 50.0), (340.0, 200.0)]
    for x, y in wanted:
        _mark(page, x, y)
    got = find_hole_marks(_save(tmp_path, page), FRAME, (W_MM, H_MM))
    assert len(got) == 3
    for (wx, wy), (gx, gy) in zip(sorted(wanted), got):
        assert abs(gx - wx) <= 2 and abs(gy - wy) <= 2


def test_a_circle_without_a_centre_dot_is_not_a_hole_mark(tmp_path):
    page = _blank()
    _mark(page, 100.0, 100.0)
    _mark(page, 250.0, 150.0, dot=False)                    # e.g. a laser pierce point
    got = find_hole_marks(_save(tmp_path, page), FRAME, (W_MM, H_MM))
    assert len(got) == 1 and abs(got[0][0] - 100) <= 2


def test_a_hand_drawn_loop_around_a_mark_is_not_a_second_hole(tmp_path):
    page = _blank()
    _mark(page, 120.0, 120.0)
    cv2.ellipse(page, _px(120.0, 120.0), (110, 80), 10, 0, 300, 0, 5)
    got = find_hole_marks(_save(tmp_path, page), FRAME, (W_MM, H_MM))
    assert len(got) == 1


def test_marks_outside_the_plate_are_ignored(tmp_path):
    page = _blank()
    _mark(page, 100.0, 100.0)
    c = (int(TX - 40), int(TY - 100))
    cv2.circle(page, c, 14, 0, 3)
    cv2.circle(page, c, 4, 0, -1)
    assert len(find_hole_marks(_save(tmp_path, page), FRAME, (W_MM, H_MM))) == 1


def test_the_heavier_of_two_concentric_arcs_is_the_cut(tmp_path):
    page = _blank()
    _arc(page, 200.0, 380.0, 200.0, 9)                      # the cut
    _arc(page, 200.0, 380.0, 220.0, 3)                      # a reference line beside it
    got = find_arc_cut(_save(tmp_path, page), FRAME, (W_MM, H_MM), [220.0, 200.0, 5.0])
    assert got is not None
    radius, (cx, cy), _ev = got
    assert radius == 200.0 and abs(cx - 200) <= 3 and abs(cy - 380) <= 3


def test_which_arc_is_heavier_decides_not_which_is_smaller(tmp_path):
    page = _blank()
    _arc(page, 200.0, 380.0, 200.0, 3)
    _arc(page, 200.0, 380.0, 220.0, 9)
    got = find_arc_cut(_save(tmp_path, page), FRAME, (W_MM, H_MM), [200.0, 220.0])
    assert got is not None and got[0] == 220.0


def test_two_arcs_of_alike_weight_choose_nothing(tmp_path):
    page = _blank()
    _arc(page, 200.0, 380.0, 200.0, 6)
    _arc(page, 200.0, 380.0, 220.0, 6)
    assert find_arc_cut(_save(tmp_path, page), FRAME, (W_MM, H_MM), [200.0, 220.0]) is None


def test_a_printed_radius_that_is_not_drawn_finds_no_arc(tmp_path):
    page = _blank()
    _arc(page, 200.0, 380.0, 200.0, 6)
    assert find_arc_cut(_save(tmp_path, page), FRAME, (W_MM, H_MM), [137.0]) is None
