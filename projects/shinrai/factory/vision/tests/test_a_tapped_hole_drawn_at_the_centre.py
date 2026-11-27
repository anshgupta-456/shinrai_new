"""A plate's one tapped hole, called out only by its thread and drawn at the plate's centre (`plate_face`).

MEASURED 2026-11-26 on normaldrawing_2 ④: a 12.9 × 12.9 t3.2 plate, one circle drawn in its middle, the note
`中心にM8タップ加工` (tap M8 at the centre); the model listed `M8` as a thread and drew no hole, and no lane placed one.
"""
from __future__ import annotations

import copy
from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

import factory_pipeline as FP  # noqa: E402
import plate_face as PF  # noqa: E402

IR = {"units": "mm", "view": "front",
      "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 12.9, "height": 12.9}],
      "dimensions": [], "features": [], "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2, "op": "add"}],
      "manufacturing": {"thread_specs": ["M8"]}}


def _sheet(tmp_path: Path, *, ring_at=(0.5, 0.5), ring_r: int = 38, leader: bool = True) -> Path:
    """Part ④ as drawn: a small square on a wide page, a ring in it, a leader out to the note on the right."""
    img = np.full((560, 1650), 255, np.uint8)
    x0, y0, side = 240, 220, 155
    cv2.rectangle(img, (x0, y0), (x0 + side, y0 + side), 0, 3)
    cx, cy = int(x0 + ring_at[0] * side), int(y0 + ring_at[1] * side)
    cv2.circle(img, (cx, cy), ring_r, 0, 2)
    if leader:
        cv2.line(img, (cx + ring_r, cy - 10), (x0 + side + 60, y0 + 50), 0, 2)
        cv2.putText(img, "M8 tap", (x0 + side + 70, y0 + 60), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 0, 2)
    cv2.line(img, (x0, y0 + side + 40), (x0 + side, y0 + side + 40), 0, 2)
    cv2.putText(img, "12.9", (x0 + 40, y0 + side + 90), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 0, 2)
    path = tmp_path / "part4.png"
    cv2.imwrite(str(path), img)
    return path


def test_the_tapped_hole_is_placed_at_the_centre(tmp_path) -> None:
    out, rec = PF.centre_thread_hole(_sheet(tmp_path), copy.deepcopy(IR))
    assert rec is not None and rec["thread"] == "M8"
    holes = [f for f in out["features"] if f["kind"] == "hole"]
    assert holes == [{"kind": "hole", "id": "hc1", "center": [6.45, 6.45], "diameter": 8.0,
                      "position_source": "ink_measured"}]
    assert [c["code"] for c in out["clarify"]] == ["tapped_hole_at_centre_note"]


def test_a_ring_away_from_the_centre_is_not_this_hole(tmp_path) -> None:
    out, rec = PF.centre_thread_hole(_sheet(tmp_path, ring_at=(0.28, 0.3), ring_r=30), copy.deepcopy(IR))
    assert rec is None and out["features"] == []


def test_a_ring_far_smaller_than_the_thread_is_not_this_hole(tmp_path) -> None:
    out, rec = PF.centre_thread_hole(_sheet(tmp_path, ring_r=12), copy.deepcopy(IR))
    assert rec is None


@pytest.mark.parametrize("change", ["two_threads", "a_hole_already", "no_thread", "two_bodies"])
def test_only_one_plate_one_thread_and_no_hole_yet(tmp_path, change) -> None:
    ir = copy.deepcopy(IR)
    if change == "two_threads":
        ir["manufacturing"]["thread_specs"] = ["M8", "M5"]
    elif change == "a_hole_already":
        ir["features"] = [{"kind": "hole", "id": "h1", "center": [3, 3], "diameter": 3}]
    elif change == "no_thread":
        ir["manufacturing"]["thread_specs"] = []
    else:
        ir["entities"].append({"kind": "circle", "id": "boss", "center": [20, 6], "diameter": 5})
    out, rec = PF.centre_thread_hole(_sheet(tmp_path), ir)
    assert rec is None and out is ir


def test_the_plate_reader_offers_it_last_and_switched(tmp_path, monkeypatch) -> None:
    out = FP._centre_thread_hole(copy.deepcopy(IR), _sheet(tmp_path))
    assert len(out["features"]) == 1
    monkeypatch.setenv("FACTORY_CENTRE_THREAD_HOLE", "0")
    assert FP._centre_thread_hole(copy.deepcopy(IR), _sheet(tmp_path))["features"] == []
    src = Path(FP.__file__).read_text(encoding="utf-8")
    assert "moved = await asyncio.to_thread(_centre_thread_hole, moved, Path(page))" in src
