"""A stated hole size the drawing contradicts, because the φ after a handwritten number was read as a 0.

MEASURED 2026-11-26 on 4586-HT: the second plate's `10φ` came back Ø100 on a 170 x 125 plate; the ring drawn there
measures about 10 mm at the sketch's own scale (2.8 px/mm), and Ø10 agrees with it.
"""
from __future__ import annotations

import copy
from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

import plate_face as PF  # noqa: E402

BOX = (376, 200, 850, 544)                       # HT part 2's outline on its crop: 474 x 344 px for 170 x 125 mm


def _page(tmp_path: Path, ring_px: float | None, *, name="p.png") -> Path:
    img = np.full((760, 1200), 255, np.uint8)
    x0, y0, x1, y1 = BOX
    cv2.rectangle(img, (x0, y0), (x1, y1), 0, 2)
    cv2.rectangle(img, (10, 10), (1190, 750), 0, 2)          # the form's frame, nearly the plate's proportions
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    for k in range(x0 - 60, x1 + 60, 30):             # a dash-dot centre line across, and one down, through the hole
        cv2.line(img, (k, cy), (k + 18, cy), 0, 1)
    for k in range(y0 - 60, y1 + 60, 30):
        cv2.line(img, (cx, k), (cx, k + 18), 0, 1)
    cv2.line(img, (x0 - 40, y0 - 40), (x1 + 40, y0 - 40), 0, 1)   # the width's dimension line
    if ring_px:
        cv2.circle(img, (cx, cy), int(ring_px), 0, 2)
    path = tmp_path / name
    cv2.imwrite(str(path), img)
    return path


def _ir(d: float) -> dict:
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 170, "height": 125}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 4, "op": "add"}],
        "features": [{"kind": "hole", "id": "h1", "center": [85, 62.5], "diameter": d, "position_source": "vlm_proposed"}],
        "dimensions": [{"type": "diameter", "id": "dh", "value": d, "target": "h1", "source": "vlm"}],
        "metadata": {},
    }


def test_the_ten_read_as_a_hundred_is_corrected(tmp_path) -> None:
    out, notes = PF.phi_read_as_zero(_page(tmp_path, 19), _ir(100))
    assert out["features"][0]["diameter"] == 10.0
    assert [d["value"] for d in out["dimensions"] if d["target"] == "h1"] == [10.0]
    rec = out["metadata"]["hole_size_read_as_zero"][0]
    assert rec["read"] == 100 and rec["used"] == 10 and 8 <= rec["drawn_mm"] <= 20
    assert [n["code"] for n in notes] == ["hole_size_read_as_zero"]


def test_a_hole_drawn_at_its_stated_size_is_left_alone(tmp_path) -> None:
    out, notes = PF.phi_read_as_zero(_page(tmp_path, 135), _ir(100))      # 270 px across = ~97 mm
    assert notes == [] and out["features"][0]["diameter"] == 100


def test_no_ring_drawn_no_correction(tmp_path) -> None:
    out, notes = PF.phi_read_as_zero(_page(tmp_path, None), _ir(100))
    assert notes == [] and out["features"][0]["diameter"] == 100


def test_a_size_not_ending_in_zero_is_never_touched(tmp_path) -> None:
    out, notes = PF.phi_read_as_zero(_page(tmp_path, 19), _ir(25.4))
    assert notes == []


def test_a_correction_that_still_disagrees_is_not_made(tmp_path) -> None:
    """Ø100 drawn ~24 mm: contradicted, but Ø10 does not agree either -- a different misreading, not this one."""
    out, notes = PF.phi_read_as_zero(_page(tmp_path, 33), _ir(100))
    assert notes == [] and out["features"][0]["diameter"] == 100


def test_a_bore_of_ordinary_size_is_never_second_guessed(tmp_path) -> None:
    """1823: a Ø30 bore on a 54 mm side. Under 60 % of the short side, a size is not suspect whatever is drawn --
    here Ø60 with a ring drawn ~8 mm, which Ø6 would agree with."""
    out, notes = PF.phi_read_as_zero(_page(tmp_path, 11), _ir(60))
    assert notes == [] and out["features"][0]["diameter"] == 60


def test_a_phantom_circle_through_straight_lines_is_not_a_drawn_ring(tmp_path) -> None:
    """Only the centre lines and the outline are drawn: no ring is inked, so nothing is measured or changed."""
    out, notes = PF.phi_read_as_zero(_page(tmp_path, None), _ir(100))
    assert notes == []


def test_two_plates_are_left_alone(tmp_path) -> None:
    ir = _ir(100)
    ir["entities"].append({"kind": "rect", "id": "tab", "corner": [200, 0], "width": 40, "height": 40})
    assert PF.phi_read_as_zero(_page(tmp_path, 19), ir)[1] == []


def test_the_input_is_not_changed(tmp_path) -> None:
    ir = _ir(100)
    before = copy.deepcopy(ir)
    PF.phi_read_as_zero(_page(tmp_path, 19), ir)
    assert ir == before


def test_the_outline_is_the_plate_not_a_box_its_centre_lines_make(tmp_path) -> None:
    """4586-HT part 1: centre lines and dimension lines make boxes too; the plate is the largest of its shape."""
    gray = PF._gray(_page(tmp_path, 19))
    box = PF.outline_for(gray, 170, 125)
    assert box is not None and abs(box.x0 - BOX[0]) <= 4 and abs(box.y1 - BOX[3]) <= 4 and abs(box.x1 - BOX[2]) <= 4


def test_the_switch_is_registered() -> None:
    from factory_kernel.switches import ALLOWED_SWITCHES

    assert "FACTORY_DRAWN_HOLE_SIZE" in ALLOWED_SWITCHES
