"""A plate the reader turned is turned back to the drawing before CV places its holes.

MEASURED 2026-09-25 on 097-260710-2233-BIN page 2: Slide Plate B is drawn 120 wide x 250
tall; the vision model read it 250 x 120. The CV lane locates rings as fractions of the
DRAWN outline and scales them onto the READ plate, so nine holes it found correctly were
placed in nonsense positions and one ran off the plate. With the plate turned, the same
pass places all nine on the sheet's 2-M8 / 4-φ7 / 3-φ10 pattern.
"""
from __future__ import annotations

import inspect

from engineering_parser import cv_live as C


def _read(w: float = 250.0, h: float = 120.0, *, features: list | None = None) -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0], "width": w, "height": h}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": w, "target": "plate.w", "source": "vlm"},
            {"type": "linear", "id": "h", "value": h, "target": "plate.h", "source": "vlm"},
            {"type": "linear", "id": "x1", "value": 20.0, "target": "h1.x", "source": "vlm"},
        ],
        "features": features if features is not None else [
            {"kind": "hole", "id": "h1", "center": [20.0, 100.0], "diameter": 7.0}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 6.0}],
        "metadata": {},
    }


def test_a_plate_drawn_upright_and_read_lying_down_is_turned() -> None:
    out = C._turn_plate_to_drawing(_read(), drawn_aspect=0.4787)
    assert out is not None
    plate = out["entities"][0]
    assert (plate["width"], plate["height"]) == (120.0, 250.0)
    assert out["features"][0]["center"] == [100.0, 20.0]
    assert [d["target"] for d in out["dimensions"]] == ["plate.h", "plate.w", "h1.y"]
    assert out["metadata"]["plate_turned_to_drawing"]["read"] == [250.0, 120.0]


def test_a_plate_read_as_drawn_is_left_alone() -> None:
    assert C._turn_plate_to_drawing(_read(), drawn_aspect=2.05) is None


def test_a_near_square_plate_is_never_turned() -> None:
    assert C._turn_plate_to_drawing(_read(100.0, 95.0), drawn_aspect=0.95) is None


def test_an_aspect_that_matches_neither_way_changes_nothing() -> None:
    assert C._turn_plate_to_drawing(_read(), drawn_aspect=1.2) is None


def test_a_plate_with_slots_or_windows_keeps_the_reading() -> None:
    slot = [{"kind": "rect_cutout", "id": "w1", "corner": [10.0, 10.0], "width": 20.0, "height": 5.0}]
    assert C._turn_plate_to_drawing(_read(features=slot), drawn_aspect=0.4787) is None


def test_the_cv_pass_is_asked_again_in_the_turned_frame() -> None:
    src = inspect.getsource(C.apply_cv_to_pipeline_ir)
    turn = src.index("_turn_plate_to_drawing(")
    assert src.index("extract_cv_geometry(", turn) > turn
    assert turn < src.index("_stamp_cv_holes(")
