"""A plate whose foot steps and whose ends are cut off by short flats, read on the outline lane's second look.

MEASURED 2026-11-27 on normaldrawing_2 ② (a photographed hand sketch): a 90 × 91.6 triangle whose foot steps down 1.6 mm
twice (10 | 20 | 30 | 20 | 10) and whose two sharp ends are cut off by 3 mm flats, each `3` written on a little bracket.
The first look refused it: its left chain `90 | 1.6` disagreed with the right side's `1.6`, which dimensions only the
right END. The synthetic sheet below is drawn with the real sheet's traps: the photo's lean (the foot falls 0.058, the
upright side leans 0.043), the left chain's `90` tick drawn 15 px below the foot it measures, a `3` written touching
its bracket, `R3` and a title line near the brackets, and the whole-plate reading the model gave (right `[1.6]`,
top `[]`).
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

import plate_outline as PO  # noqa: E402

W, H = 1654, 947
#: ②, upright, in page pixels: H level 618, L level 645 (the tabs), the right flat from 593, the top flat to 283.
POLY = [(251, 176), (251, 618), (322, 618), (322, 645), (446, 645), (446, 618), (636, 618), (636, 645), (777, 645),
        (777, 618), (833, 618), (833, 593), (283, 176)]
TRUE = [(0.0, 91.6), (0.0, 1.6), (10.0, 1.6), (10.0, 0.0), (30.0, 0.0), (30.0, 1.6), (60.0, 1.6), (60.0, 0.0),
        (80.0, 0.0), (80.0, 1.6), (90.0, 1.6), (90.0, 4.6), (3.0, 91.6)]
READING = {"top": [], "bottom": [10, 20, 30, 20, 10], "left": [90, 1.6], "right": [1.6], "holes": []}
FALL, LEAN = -0.058, 0.043


def sheet_2(tmp_path: Path, *, lean: bool = True) -> Path:
    img = np.full((H, W), 255, np.uint8)
    cv2.polylines(img, [np.array(POLY, np.int32)], True, 0, 3)
    # bottom chain 10 | 20 | 30 | 20 | 10
    cv2.line(img, (251, 704), (833, 704), 0, 2)
    for x in (251, 322, 446, 636, 777, 833):
        cv2.line(img, (x, 692), (x, 716), 0, 2)
    for text, x in (("10", 270), ("20", 370), ("30", 530), ("20", 690), ("10", 790)):
        cv2.putText(img, text, (x, 750), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 0, 2)
    # left chain 90 | 1.6, its 90 tick drawn BELOW the foot's upper level (618), between the two levels
    cv2.line(img, (172, 176), (172, 655), 0, 2)
    for y in (176, 633, 655):
        cv2.line(img, (160, y), (184, y), 0, 2)
    cv2.putText(img, "90", (100, 420), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 0, 2)
    cv2.putText(img, "1.6", (95, 690), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 0, 2)
    # the top flat's bracket, its `3` written touching the bar from above
    cv2.line(img, (246, 131), (279, 131), 0, 2)
    for x in (246, 279):
        cv2.line(img, (x, 119), (x, 143), 0, 2)
    cv2.putText(img, "3", (254, 129), cv2.FONT_HERSHEY_SIMPLEX, 0.7, 0, 2)
    # the right end's bracket 3 | 1.6, its numbers beside and below it
    cv2.line(img, (886, 593), (886, 645), 0, 2)
    for y in (593, 618, 645):
        cv2.line(img, (874, y), (898, y), 0, 2)
    cv2.putText(img, "3", (905, 615), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 0, 2)
    cv2.putText(img, "1.6", (950, 650), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 0, 2)
    # what else is written near the brackets
    cv2.putText(img, "R3", (300, 165), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 0, 2)
    cv2.putText(img, "R3", (860, 560), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 0, 2)
    cv2.putText(img, "(2) t1.6 x16", (90, 80), cv2.FONT_HERSHEY_SIMPLEX, 1.2, 0, 2)
    # a stroke of writing near the top-left end: a line crossed twice, but in its middle, not at its ends (the title's
    # キ is a line crossed by strokes); it is no dimension line
    cv2.line(img, (228, 100), (300, 100), 0, 2)
    for x in (252, 276):
        cv2.line(img, (x, 88), (x, 112), 0, 2)
    if lean:
        # the photo's lean: the inverse of what `deshear` undoes
        m = np.float32([[1.0, -LEAN, LEAN * H / 2.0], [-FALL, 1.0, FALL * W / 2.0]])
        img = cv2.warpAffine(img, cv2.invertAffineTransform(m), (W, H), flags=cv2.INTER_LINEAR, borderValue=255)
    path = tmp_path / "plate2.png"
    cv2.imwrite(str(path), img)
    return path


def _cycle(corners) -> list[tuple[float, float]]:
    pts = [tuple(map(float, c)) for c in corners]
    k = pts.index(min(pts))
    return pts[k:] + pts[:k]


def _model(short: dict | None = None):
    """The model: the whole-plate reading it gave for ②, and for a boxed short line what it read there."""
    short = {"left to right": [3], "top to bottom": [3, 1.6]} if short is None else short
    asked = []

    async def fake(png, prompt, schema, name, max_tokens, *, image_b64=None):
        asked.append(name)
        if name == "plate_outline_chains":
            return READING
        if name == "short_dimension_line":
            for order, numbers in short.items():
                if order in prompt:
                    return {"numbers": numbers}
            return {"numbers": []}
        return None

    return fake, asked


def test_a_stepped_foot_and_its_flats_are_read_on_the_second_look(tmp_path, monkeypatch) -> None:
    import bend_look as BL

    fake, asked = _model()
    monkeypatch.setattr(BL, "_ask_json", fake)
    got = asyncio.run(PO.read_outline(sheet_2(tmp_path), model_size=(90.0, 90.0)))
    assert isinstance(got, dict), got
    assert (got["width"], got["height"]) == (90.0, 91.6)
    assert _cycle(got["corners"]) == _cycle(TRUE)
    assert sorted((s["side"], tuple(s["numbers"]), s["anchored"]) for s in got["short_lines"]) == [
        ("right", (3.0, 1.6), "end"), ("top", (3.0,), "start")]
    assert got["second_look"]["first_refused"] and abs(got["second_look"]["fall"] - FALL) < 0.012
    assert asked.count("plate_outline_chains") == 1, "the whole plate is read once, on the first look"


def test_without_its_short_brackets_the_outline_is_refused_not_cut_short(tmp_path, monkeypatch) -> None:
    """The flats' corners stand on no printed tick: never a triangle without its flats."""
    import bend_look as BL

    fake, _asked = _model(short={})
    monkeypatch.setattr(BL, "_ask_json", fake)
    got = asyncio.run(PO.read_outline(sheet_2(tmp_path), model_size=(90.0, 90.0)))
    assert isinstance(got, str), got


def test_no_second_look_when_an_axis_has_no_chain_at_all(tmp_path, monkeypatch) -> None:
    """Nothing the second look reads can size an axis the plate's chains leave out (seen live on the corpus: a
    second look taken, and its model questions asked, for a part whose reading had no chain across it)."""
    import bend_look as BL

    fake, asked = _model()

    async def no_height(png, prompt, schema, name, max_tokens, *, image_b64=None):
        got = await fake(png, prompt, schema, name, max_tokens, image_b64=image_b64)
        return {**got, "left": [], "right": []} if name == "plate_outline_chains" else got

    monkeypatch.setattr(BL, "_ask_json", no_height)
    got = asyncio.run(PO.read_outline(sheet_2(tmp_path), model_size=(90.0, 90.0)))
    assert isinstance(got, str) and "second look" not in got and "short_dimension_line" not in asked, (got, asked)


def test_the_short_lines_are_the_brackets_not_the_numbers_beside_them(tmp_path) -> None:
    png = sheet_2(tmp_path, lean=False)
    gray = PO._gray(png)
    outline = PO.outline_faces(gray, eps=PO.FINE_EPS)[0]
    found = PO.short_lines(gray, outline)
    assert sorted((ln["side"], ln["anchored"]) for ln in found) == [("right", "end"), ("top", "start")], found
    lines = {(ln["side"], ln["anchored"]): ln for ln in found}
    assert len(lines[("top", "start")]["ticks"]) == 2, "the `3` written on the bar is not a tick"
    assert len(lines[("right", "end")]["ticks"]) == 3


def test_the_outline_is_stood_upright_by_its_own_edges(tmp_path) -> None:
    gray = PO._gray(sheet_2(tmp_path))
    fall, lean = PO.edge_shear(PO.outline_faces(gray, eps=PO.FINE_EPS)[0].corners)
    assert abs(fall - FALL) < 0.012 and abs(lean - LEAN) < 0.012
    upright = PO.outline_faces(PO.deshear(gray, fall, lean), eps=PO.FINE_EPS)[0]
    assert 13 <= len(upright.corners) <= PO.MAX_CORNERS_FINE


def test_a_chain_of_one_end_has_no_vote_on_the_side() -> None:
    assert PO.axis_total([[90, 1.6], [1.6]], 90.0) == "one chain (91.6) and nothing that agrees with it"
    assert PO.axis_total([[90, 1.6], [1.6]], 90.0, spanning=[91.6]) == 91.6
    assert PO.axis_total([[20, 70, 20], [11, 79, 20]]) == 110
    assert isinstance(PO.axis_total([[20, 70, 20], [11, 70, 20]]), str), "two full chains that disagree"
    assert isinstance(PO.axis_total([[90, 1.6], [3, 1.6]], 91.6 + 5), str)


def test_a_short_chain_is_counted_from_the_end_it_is_drawn_at() -> None:
    assert PO.partial_anchors([246, 279], [3], "start", 251, 833, 90.0) == [(251.0, 0.0), (279.0, 3.0)]
    assert PO.partial_anchors([593, 618, 645], [3, 1.6], "end", 176, 645, 91.6) == [
        (593.0, 87.0), (618.0, 90.0), (645.0, 91.6)]
    assert PO.partial_anchors([593, 645], [3, 1.6], "end", 176, 645, 91.6) is None, "one tick short"
    assert PO.partial_anchors([251, 600], [50], "start", 251, 833, 90.0) is None, "not short: half the side"
    assert PO.partial_anchors([593, 618, 645], [3, 1.6], "middle", 176, 645, 91.6) is None


def test_a_wobble_on_a_straight_edge_may_fold_away_a_drawn_edge_may_not() -> None:
    wobble = PO.Outline(0, 0, 100, 100, [(0, 0), (0, 100), (40, 100), (60, 102), (100, 100), (100, 0)], eps_px=12.0)
    assert PO._a_wobble(wobble, 3)
    chamfer = PO.Outline(0, 0, 100, 100, [(0, 0), (0, 100), (100, 100), (100, 20), (80, 0)], eps_px=12.0)
    assert not PO._a_wobble(chamfer, 4), "a chamfer's two corners are drawn edges, not a wobble"


def _chamfered(tmp_path: Path) -> Path:
    """A 110 × 110 plate (560 px) with its top-right corner cut 20 × 20, every chain `20 | 70 | 20` drawn round it."""
    img = np.full((1150, 1150), 255, np.uint8)
    cv2.polylines(img, [np.array([(720, 300), (300, 300), (300, 860), (860, 860), (860, 425)], np.int32)], True, 0, 3)
    ticks = [300, 425, 720, 860]
    for fixed, horizontal in ((250, True), (910, True), (250, False), (910, False)):
        if horizontal:
            cv2.line(img, (300, fixed), (860, fixed), 0, 2)
            for t in ticks:
                cv2.line(img, (t, fixed - 12), (t, fixed + 12), 0, 2)
        else:
            cv2.line(img, (fixed, 300), (fixed, 860), 0, 2)
            for t in ticks:
                cv2.line(img, (fixed - 12, t), (fixed + 12, t), 0, 2)
    path = tmp_path / "chamfered.png"
    cv2.imwrite(str(path), img)
    return path


def test_two_drawn_corners_that_read_as_one_point_refuse_the_outline(tmp_path) -> None:
    """A corner 5 px off the chamfer reads as the chamfer's end: folded away as a wobble when the simplification
    allows that much, a drawn edge that reads as no length when it does not."""
    gray = PO._gray(_chamfered(tmp_path))
    reading = {"top": [20, 70, 20], "bottom": [20, 70, 20], "left": [20, 70, 20], "right": [20, 70, 20], "holes": []}
    corners = [(720, 300), (300, 300), (300, 860), (860, 860), (860, 425), (845, 405)]
    loose = PO.stitch(gray, PO.Outline(300, 300, 860, 860, corners, eps_px=20.0), reading)
    assert isinstance(loose, dict) and len(loose["corners"]) == 5, loose
    tight = PO.stitch(gray, PO.Outline(300, 300, 860, 860, corners, eps_px=4.0), reading)
    assert isinstance(tight, str) and "no length" in tight, tight


def test_a_repair_of_the_replaced_outline_goes_with_it_and_its_arcs_are_said() -> None:
    ir = {"entities": [{"kind": "path", "id": "outline", "start": [0, 0], "segments": [
        {"kind": "line", "to": [90, 0]}, {"kind": "arc", "to": [90, 6], "radius": 3},
        {"kind": "line", "to": [0, 90]}, {"kind": "line", "to": [0, 0]}]}],
        "metadata": {"arc_chord_repair": ["outline"], "outline_rebuilt_from_extent": ["outline", "other"]}}
    found = {"width": 90.0, "height": 91.6, "corners": TRUE, "holes": []}
    out = PO.apply_to_ir(ir, found)
    meta = out["metadata"]
    assert "arc_chord_repair" not in meta and meta["outline_rebuilt_from_extent"] == ["other"]
    assert meta["plate_from_chains"]["rounded_corners_square"] == 2
