"""Slots drawn along a diagonal, placed by the chain printed beside them (`plate_outline.slots_along_a_chain`).

MEASURED 2026-11-27 on normaldrawing_2 ①: two cut-outs `切抜 1.6×20×2` on the diagonal from the notch's corner (11, 11)
to the Ø8.2 at (90, 90), their chain `10 | 20 | 30 | 20` drawn beside them by hand, in two strokes. The synthetic sheet
below is ①'s plate (notch, chamfer, three holes on tick crossings) with the slots drawn NOT to scale along that diagonal,
a dashed centre line through them, a leader line inside the plate and the chain drawn in two strokes.
"""
from __future__ import annotations

import asyncio
import math
from pathlib import Path

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

import plate_outline as PO  # noqa: E402

X0, Y0, X1, Y1 = 300, 300, 860, 860
TOP = [300, 425, 720, 860]          # 20 | 70 | 20
BOTTOM = [300, 405, 720, 860]       # 11 | 79 | 20
LEFT = [300, 425, 760, 860]         # 20 | 79 | 11 (from the top)
RIGHT = [300, 425, 720, 860]        # 20 | 70 | 20
READ = {"top": [20, 70, 20], "bottom": [11, 79, 20], "left": [20, 79, 11], "right": [20, 70, 20],
        "holes": [{"diameter": 8.2, "count": 3}]}
CORNER, HOLE = np.array([412.0, 760.0]), np.array([720.0, 425.0])     # (11, 11) and (90, 90) mm
AXIS = (HOLE - CORNER) / np.linalg.norm(HOLE - CORNER)
NORMAL = np.array([AXIS[1], -AXIS[0]])                                  # toward the upper left
#: where each slot's ends are drawn, in pixels along the axis from the corner -- not to scale (10-30, 60-80 mm)
SLOTS_PX = [(50, 150), (250, 350)]
SLOT_WIDE = 28


def _p(t: float, off: float = 0.0) -> tuple[int, int]:
    q = CORNER + AXIS * t + NORMAL * off
    return int(round(q[0])), int(round(q[1]))


def sheet(tmp_path: Path, *, leader: bool = True, chain: bool = True, mirror: bool = False) -> Path:
    img = np.full((1150, 1150), 255, np.uint8)
    pts = np.array([(TOP[2], Y0), (X0, Y0), (X0, LEFT[2]), (412, LEFT[2]), (412, Y1), (X1, Y1), (X1, RIGHT[1])],
                   np.int32)
    cv2.polylines(img, [pts], True, 0, 3)
    for ticks, fixed, horizontal in ((TOP, 250, True), (BOTTOM, 910, True), (LEFT, 250, False),
                                     (RIGHT, 910, False)):
        if horizontal:
            cv2.line(img, (ticks[0], fixed), (ticks[-1], fixed), 0, 2)
            for t in ticks:
                cv2.line(img, (t, fixed - 12), (t, fixed + 12), 0, 2)
        else:
            cv2.line(img, (fixed, ticks[0]), (fixed, ticks[-1]), 0, 2)
            for t in ticks:
                cv2.line(img, (fixed - 12, t), (fixed + 12, t), 0, 2)
    for x, y in ((TOP[1], RIGHT[1]), (TOP[2], RIGHT[1]), (TOP[2], RIGHT[2])):
        cv2.circle(img, (x, y), 22, 0, 2)
    # the slots: closed thin rectangles along the axis, each with a dashed centre line inside
    for a, b in SLOTS_PX:
        corners = [_p(a, -SLOT_WIDE / 2), _p(b, -SLOT_WIDE / 2), _p(b, SLOT_WIDE / 2), _p(a, SLOT_WIDE / 2)]
        cv2.polylines(img, [np.array(corners, np.int32)], True, 0, 2)
        for t in range(a + 8, b - 8, 16):
            cv2.line(img, _p(t), _p(t + 8), 0, 1)
    # the dashed axis between and beyond them
    for t in range(-40, 470, 18):
        if not any(a - 4 <= t <= b + 4 for a, b in SLOTS_PX):
            cv2.line(img, _p(t), _p(t + 9), 0, 2)
    if chain:
        # the chain beside them, by hand: from the corner's level to the far slot's end, in two strokes at two angles
        bend = 170
        cv2.line(img, _p(-4, 70), _p(bend, 58), 0, 2)
        cv2.line(img, _p(bend - 20, 59), _p(SLOTS_PX[-1][1] + 2, 50), 0, 2)
        for t in (0, 50, 150, 250, 350):
            off = 70 - 12 * min(t, bend) / bend - (8 * (t - bend) / 180 if t > bend else 0)
            cv2.line(img, _p(t, off - 10), _p(t, off + 10), 0, 2)
    if mirror:
        cv2.line(img, _p(10, -64), _p(330, -64), 0, 2)      # another line along them, on the other side
    if leader:
        cv2.line(img, (480, 820), (580, 650), 0, 2)          # the callout's leader, thin and long, but open
    cv2.putText(img, "1.6x20x2", (430, 845), cv2.FONT_HERSHEY_SIMPLEX, 0.8, 0, 2)
    path = tmp_path / "plate1.png"
    cv2.imwrite(str(path), img)
    return path


def _model(slot_answer: dict | None = None):
    answer = slot_answer if slot_answer is not None else {"numbers": [10, 20, 30, 20], "slot_width": 1.6,
                                                          "slot_length": 20, "slot_count": 2}

    async def fake(png, prompt, schema, name, max_tokens, *, image_b64=None):
        if name == "plate_outline_chains":
            return READ
        if name == "slot_chain":
            return answer
        return None

    return fake


def test_the_slots_are_placed_by_their_chain(tmp_path, monkeypatch) -> None:
    import bend_look as BL

    monkeypatch.setattr(BL, "_ask_json", _model())
    got = asyncio.run(PO.read_outline(sheet(tmp_path)))
    assert isinstance(got, dict), got
    assert got.get("slots"), got.get("why_no_slots")
    r = 1 / math.sqrt(2)
    want = [[round(11 + 20 * r, 3)] * 2, [round(11 + 70 * r, 3)] * 2]
    assert sorted(s["center"] for s in got["slots"]) == want
    assert {(s["length"], s["width"], s["angle"]) for s in got["slots"]} == {(20.0, 1.6, 45.0)}


def test_only_the_closed_thin_shapes_are_slots(tmp_path) -> None:
    gray = PO._gray(sheet(tmp_path))
    found = PO.drawn_slots(gray, PO.outline_faces(gray)[0])
    assert len(found) == 2, [(s["centre"], s["length"], s["width"]) for s in found]


def test_without_a_chain_the_slots_are_not_placed(tmp_path, monkeypatch) -> None:
    import bend_look as BL

    monkeypatch.setattr(BL, "_ask_json", _model())
    got = asyncio.run(PO.read_outline(sheet(tmp_path, chain=False)))
    assert isinstance(got, dict) and not got.get("slots") and "no dimension line" in got["why_no_slots"]


def test_lines_on_both_sides_are_not_one_chain(tmp_path, monkeypatch) -> None:
    import bend_look as BL

    monkeypatch.setattr(BL, "_ask_json", _model())
    got = asyncio.run(PO.read_outline(sheet(tmp_path, mirror=True)))
    assert isinstance(got, dict) and not got.get("slots") and "no dimension line" in got["why_no_slots"]


@pytest.mark.parametrize("answer, why", [
    ({"numbers": [10, 20, 30, 20], "slot_width": 1.6, "slot_length": 20, "slot_count": 3}, "counts 3"),
    ({"numbers": [10, 25, 25, 20], "slot_width": 1.6, "slot_length": 20, "slot_count": 2}, "spans"),
    ({"numbers": [10, 20, 30], "slot_width": 1.6, "slot_length": 20, "slot_count": 2}, "positions"),
    ({"numbers": [10, 20, 30, 20], "slot_width": None, "slot_length": None, "slot_count": None}, "size"),
])
def test_a_reading_that_does_not_fit_the_slots_drawn_places_none(tmp_path, monkeypatch, answer, why) -> None:
    import bend_look as BL

    monkeypatch.setattr(BL, "_ask_json", _model(answer))
    got = asyncio.run(PO.read_outline(sheet(tmp_path)))
    assert isinstance(got, dict) and not got.get("slots") and why in got["why_no_slots"], got.get("why_no_slots")


#: The stitch alone, as measured on ①: slot ends along the axis (px, from the first slot's centre), the known points on
#: it (along, x mm, y mm), the chain's extent.
ENDS = [(-58.3, 58.3), (163.4, 277.7)]
ON_AXIS = [(-118.4, 11.0, 11.0), (393.3, 90.0, 90.0)]
CHAIN = (-125.8, 276.4)


def _place(**kw):
    args = {"ends": ENDS, "on_axis": ON_AXIS, "chain": CHAIN, "numbers": [10, 20, 30, 20], "along_reads_forward": True,
            "width": 1.6, "length": 20.0, "count": 2, "tol": 39.0}
    args.update(kw)
    return PO.place_slots(args.pop("ends"), args.pop("on_axis"), args.pop("chain"), args.pop("numbers"), **args)


def test_the_measured_stitch() -> None:
    assert [s["center"] for s in _place()] == [[25.142, 25.142], [60.497, 60.497]]


def test_a_chain_read_from_its_other_end_is_turned_round() -> None:
    a = _place(numbers=[10, 20, 30, 20])
    b = _place(numbers=[20, 30, 20, 10], along_reads_forward=False)
    assert a == b
    assert isinstance(_place(numbers=[20, 30, 20, 10]), str), "read the wrong way round it does not fit"


def test_a_chain_drawn_from_the_far_known_point() -> None:
    """The same slots, their chain drawn from the hole at (90, 90) back to the first slot: read left to right it is
    `20 | 30 | 20 | 31.72`, and its positions count from the hole."""
    got = _place(chain=(-58.3, 393.3), numbers=[20, 30, 20, 31.723])
    assert not isinstance(got, str), got
    centres = sorted(tuple(s["center"]) for s in got)
    assert all(abs(c - w) <= 0.01 for c, w in zip(sum(centres, ()), (25.142, 25.142, 60.497, 60.497))), centres


def test_the_direction_comes_from_the_known_points_whichever_side() -> None:
    """A known point BEHIND the chain's start fixes the axis just as well."""
    on_axis = [(-118.4, 11.0, 11.0), (-300.0, -20.0, -20.0)]
    assert [s["center"] for s in _place(on_axis=on_axis)] == [[25.142, 25.142], [60.497, 60.497]]


@pytest.mark.parametrize("kw, why", [
    ({"on_axis": [(-118.4, 11.0, 11.0)]}, "only one known point"),
    ({"chain": (-125.8, 200.0)}, "does not end at the last slot"),
    ({"chain": (-60.0, 276.4)}, "does not start"),
    ({"chain": (-125.8, 393.3)}, "does not start"),
    ({"ends": [(-200.0, -150.0), (163.4, 277.7)]}, "behind"),
])
def test_what_refuses_the_stitch(kw, why) -> None:
    got = _place(**kw)
    assert isinstance(got, str) and why in got, got


def test_the_slots_lie_on_one_axis() -> None:
    a = {"centre": (0.0, 0.0), "length": 100.0, "width": 30.0, "dir": (0.7, -0.714)}
    b = {"centre": (150.0, -153.0), "length": 100.0, "width": 30.0, "dir": (0.7, -0.714)}
    assert PO.slot_axis([a, b], 600.0) is not None
    off = {**b, "centre": (150.0, -100.0)}
    assert PO.slot_axis([a, off], 600.0) is None, "not on one line"
    turned = {**b, "dir": (1.0, 0.0)}
    assert PO.slot_axis([a, turned], 600.0) is None, "not parallel"
    row = [{"centre": (x, y), "length": 100.0, "width": 30.0, "dir": (1.0, 0.0)} for x, y in ((0, 0), (300, 0))]
    assert PO.slot_axis([*row, {**row[0], "centre": (150.0, 10.0)}], 600.0) is not None
    assert PO.slot_axis([*row, {**row[0], "centre": (150.0, 40.0)}], 600.0) is None, "parallel, but off the line"


def test_the_slots_go_into_the_ir_in_place_of_the_model_s() -> None:
    ir = {"entities": [{"kind": "path", "id": "outline", "start": [0, 0], "segments": [
        {"kind": "line", "to": [110, 0]}, {"kind": "line", "to": [110, 110]}, {"kind": "line", "to": [0, 0]}]}],
        "features": [{"kind": "feature", "id": "s1", "feature_type": "slot", "center": [50, 50],
                      "params": {"length": 20, "width": 1.6}}],
        "dimensions": [{"type": "linear", "id": "d1", "value": 20, "target": "s1.length"}], "metadata": {}}
    found = {"width": 110.0, "height": 110.0, "corners": [(0, 0), (110, 0), (110, 110)], "holes": [],
             "slots": [{"center": [25.142, 25.142], "length": 20.0, "width": 1.6, "angle": 45.0}]}
    out = PO.apply_to_ir(ir, found)
    slots = [f for f in out["features"] if f.get("feature_type") == "slot"]
    assert [(f["id"], f["center"], f["params"]["angle"], f["position_source"]) for f in slots] == [
        ("sc1", [25.142, 25.142], 45.0, "margin_pitch_chain")]
    assert out["metadata"]["plate_from_chains"]["slots"] == 1
    assert out["dimensions"][0]["target"] == "", "a dimension of the model's slot names nothing now"
