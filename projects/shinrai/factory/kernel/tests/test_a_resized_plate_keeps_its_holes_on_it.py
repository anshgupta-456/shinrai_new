"""Holes laid out on a plate the sheet's chains then resized are laid out again on the plate that exists.

MEASURED 2026-11-26 on normaldrawing_2 page 2: the model's 130 x 130 plate had two Ø4 holes laid out at y = 116 and
125; the chain cross-check then made the plate 110 x 110 (the sheet's 20 | 70 | 20) and nothing looked at the holes
again, so the part shipped with two holes off it (`holes_off_plate`).
"""
from __future__ import annotations

import copy
from pathlib import Path

from factory_kernel.hole_normalize import normalize_holes_in_plate, relay_off_plate_holes


def _ir(holes) -> dict:
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 110, "height": 110}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2, "op": "add"}],
        "features": [{"kind": "hole", "id": f"h{i}", "center": c, "diameter": 4, "position_source": src}
                     for i, (c, src) in enumerate(holes)],
        "dimensions": [], "metadata": {},
    }


def _inside(ir) -> bool:
    return all(0 < f["center"][0] < 110 and 0 < f["center"][1] < 110 for f in ir["features"])


def test_holes_left_off_a_shrunk_plate_are_put_back_on_it() -> None:
    out, notes = relay_off_plate_holes(_ir([([65, 116], "pitch_centred"), ([65, 125], "pitch_centred")]))
    assert _inside(out) and [n["code"] for n in notes] == ["hole_position_adjusted"]


def test_holes_already_on_the_plate_are_not_touched() -> None:
    ir = _ir([([30, 30], "vlm_proposed"), ([80, 80], "vlm_proposed")])
    out, notes = relay_off_plate_holes(copy.deepcopy(ir))
    assert out == ir and notes == []


def test_a_hole_read_off_the_sheet_stays_where_it_was_read() -> None:
    """Only when SOME holes are off: a located one stays (for verify to report); the laid-out one moves."""
    out, _ = relay_off_plate_holes(_ir([([30, 30], "read"), ([65, 116], "midline_default"), ([20, 120], "read")]))
    by_id = {f["id"]: f["center"] for f in out["features"]}
    assert by_id["h0"] == [30, 30] and by_id["h2"] == [20, 120] and 0 < by_id["h1"][1] < 110


def test_the_normalizer_still_does_it() -> None:
    out, notes = normalize_holes_in_plate(_ir([([65, 116], "pitch_centred"), ([65, 125], "pitch_centred")]))
    assert _inside(out) and "hole_position_adjusted" in [n["code"] for n in notes]


def test_the_sheet_corrections_do_it_after_a_resize() -> None:
    src = (Path(__file__).resolve().parents[2] / "vision" / "factory_pipeline.py")
    if not src.exists():
        src = Path("/app/vision/factory_pipeline.py")
    text = src.read_text(encoding="utf-8")
    body = text[text.index("def apply_sheet_corrections("):]
    body = body[:body.index("\ndef ")]
    assert "relay_off_plate_holes(ir)" in body and "_plate_size(ir) != size_before" in body
