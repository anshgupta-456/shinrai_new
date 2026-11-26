"""A plate with a cut corner (a chamfer, a notch) read from its drawn outline and the chains around it (`plate_outline`).

MEASURED 2026-11-26 on normaldrawing_2 ① and ③ (hand sketches, not to scale): the rectangle lane finds no outline, the
model traced ①'s notch as 110 × 121 and listed none of the holes it measured. The synthetic sheets below are drawn with
the real sheets' traps: ①'s bottom chain puts its `11` tick almost under the top chain's `20`, a hole drawn with
crossed centre lines (⊕), circles of text (φ) beside the holes, two hole sizes with one drawn mid-span, and the model
listing a size again beside each hole.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

import plate_outline as PO  # noqa: E402

#: The plate's box on the synthetic page, and where each chain's ticks are drawn (px) -- unevenly, as by hand.
X0, Y0, X1, Y1 = 300, 300, 860, 860
TOP = [300, 425, 720, 860]          # 20 | 70 | 20
BOTTOM = [300, 405, 720, 860]       # 11 | 79 | 20
LEFT = [300, 425, 760, 860]         # 20 | 79 | 11 (from the top)
RIGHT = [300, 425, 720, 860]        # 20 | 70 | 20

READ_1 = {"top": [20, 70, 20], "bottom": [11, 79, 20], "left": [20, 79, 11], "right": [20, 70, 20],
          "holes": [{"diameter": 8.2, "count": 3}]}


def _chains(img) -> None:
    cv2.line(img, (TOP[0], 250), (TOP[-1], 250), 0, 2)
    for x in TOP:
        cv2.line(img, (x, 238), (x, 262), 0, 2)
    cv2.line(img, (BOTTOM[0], 910), (BOTTOM[-1], 910), 0, 2)
    for x in BOTTOM:
        cv2.line(img, (x, 898), (x, 922), 0, 2)
    cv2.line(img, (250, LEFT[0]), (250, LEFT[-1]), 0, 2)
    for y in LEFT:
        cv2.line(img, (238, y), (262, y), 0, 2)
    cv2.line(img, (910, RIGHT[0]), (910, RIGHT[-1]), 0, 2)
    for y in RIGHT:
        cv2.line(img, (898, y), (922, y), 0, 2)
    for text, at in (("20", (340, 225)), ("70", (550, 225)), ("20", (770, 225)), ("11", (330, 960)),
                     ("79", (550, 960)), ("20", (770, 960))):
        cv2.putText(img, text, at, cv2.FONT_HERSHEY_SIMPLEX, 1.0, 0, 2)


def _phi(img, x: int, y: int) -> None:
    """A φ written beside a hole: a small circle with a stroke through it, then digits."""
    cv2.circle(img, (x, y), 10, 0, 2)
    cv2.line(img, (x, y - 18), (x, y + 18), 0, 2)
    cv2.putText(img, "8.2", (x + 16, y + 10), cv2.FONT_HERSHEY_SIMPLEX, 0.8, 0, 2)


def _crosshair(img, x: int, y: int, reach: int = 60) -> None:
    for k in range(-reach, reach, 12):
        cv2.line(img, (x + k, y), (x + k + 7, y), 0, 2)
        cv2.line(img, (x, y + k), (x, y + k + 7), 0, 2)


def sheet_1(tmp_path: Path, *, notch_x: int = 412, inner_ring: bool = False) -> Path:
    """① : chamfer top-right (90 / 20), notch bottom-left (11 × 11), three Ø8.2 holes on tick crossings."""
    img = np.full((1150, 1150), 255, np.uint8)
    pts = np.array([(TOP[2], Y0), (X0, Y0), (X0, LEFT[2]), (notch_x, LEFT[2]), (notch_x, Y1), (X1, Y1),
                    (X1, RIGHT[1])], np.int32)
    cv2.polylines(img, [pts], True, 0, 3)
    _chains(img)
    for x, y in ((TOP[1], RIGHT[1]), (TOP[2], RIGHT[1]), (TOP[2], RIGHT[2])):
        cv2.circle(img, (x, y), 22, 0, 2)
    _crosshair(img, TOP[2], RIGHT[1])
    _phi(img, 520, 520)
    _phi(img, 600, 780)
    if inner_ring:
        # the hole drawn a little off its crossing, and a smaller full circle of ink right on it (on ① the crossed
        # centre lines and the hole's own arcs made one, inked all the way round)
        cv2.circle(img, (TOP[2], RIGHT[2]), 22, 255, 3)
        cv2.circle(img, (TOP[2] + 8, RIGHT[2] + 6), 22, 0, 2)
        cv2.circle(img, (TOP[2], RIGHT[2]), 8, 0, 2)
    path = tmp_path / "plate1.png"
    cv2.imwrite(str(path), img)
    return path


def sheet_3(tmp_path: Path, *, stubs: bool = False) -> Path:
    """③ : chamfer top-right; Ø7.9 at three crossings, Ø4.2 at one crossing and drawn once mid-span."""
    img = np.full((1150, 1150), 255, np.uint8)
    pts = np.array([(TOP[2], Y0), (X0, Y0), (X0, Y1), (X1, Y1), (X1, RIGHT[1])], np.int32)
    cv2.polylines(img, [pts], True, 0, 3)
    _chains(img)
    for x, y in ((TOP[1], RIGHT[1]), (TOP[2], RIGHT[1]), (TOP[2], RIGHT[2])):
        cv2.circle(img, (x, y), 22, 0, 2)
    cv2.circle(img, (TOP[1], RIGHT[2]), 11, 0, 2)         # Ø4.2 on a crossing
    cv2.circle(img, (572, RIGHT[1]), 11, 0, 2)            # Ø4.2 mid-span: no printed tick places it
    _phi(img, 640, 520)
    if stubs:
        # the other chains' extension lines run on past the plate, beside its right side: two short stubs far apart,
        # nearer the side than its dimension line (on ① they were taken for that line and its ticks were lost)
        cv2.line(img, (X1 + 20, 230), (X1 + 20, 276), 0, 2)
        cv2.line(img, (X1 + 20, 884), (X1 + 20, 930), 0, 2)
    path = tmp_path / "plate3.png"
    cv2.imwrite(str(path), img)
    return path


def _outline(png: Path):
    return PO.outline_faces(PO._gray(png))[0]


def _cycle(corners) -> list[tuple[float, float]]:
    """The corners in their drawn order, starting from the smallest (the face may be traced from any corner)."""
    pts = [tuple(map(float, c)) for c in corners]
    k = pts.index(min(pts))
    return pts[k:] + pts[:k]


def test_the_outline_is_the_white_its_lines_enclose(tmp_path) -> None:
    o = _outline(sheet_1(tmp_path))
    assert len(o.corners) == 7
    assert abs(o.x0 - X0) <= 4 and abs(o.y1 - Y1) <= 4


def test_each_side_s_ticks_are_found_and_valued_by_its_chain(tmp_path) -> None:
    png = sheet_1(tmp_path)
    g, o = PO._gray(png), _outline(png)
    a = PO.side_anchors(PO.side_ticks(g, o, "bottom"), [11, 79, 20], o.x0, o.x1)
    assert a is not None and [mm for _p, mm in a] == [0.0, 11.0, 90.0, 110.0]
    assert abs(a[1][0] - BOTTOM[1]) <= 3
    a = PO.side_anchors(PO.side_ticks(g, o, "left"), [20, 79, 11], o.y0, o.y1)
    assert a is not None and abs(a[2][0] - LEFT[2]) <= 3 and a[2][1] == 99.0


def test_a_chain_whose_ticks_do_not_match_it_gives_no_anchors() -> None:
    assert PO.side_anchors([300, 425, 600, 720, 860], [20, 70, 20], 300, 860) is None
    assert PO.side_anchors([425], [20, 70, 20], 300, 860) is None
    # both end ticks drawn a little inside the plate still count as the ends (①'s bottom-left: 20 px)
    assert PO.side_anchors([320, 405, 720, 850], [11, 79, 20], 300, 860) is not None


def test_a_corner_or_hole_takes_a_tick_only_when_clearly_nearest() -> None:
    anchors = [(300.0, 0.0), (405.0, 11.0), (425.0, 20.0), (860.0, 110.0)]
    assert PO.snap(406, anchors, 560) == 11.0
    assert PO.snap(415, anchors, 560) is None                     # between 11 and 20
    assert PO.snap(560, anchors, 560) is None                     # far from every tick
    assert PO.snap(722, [(720.0, 90.0), (725.0, 90.0)], 560) == 90.0   # two chains agreeing


def test_the_cut_corner_plate_is_built_from_its_chains(tmp_path) -> None:
    png = sheet_1(tmp_path)
    got = PO.stitch(PO._gray(png), _outline(png), READ_1)
    assert isinstance(got, dict), got
    assert _cycle(got["corners"]) == _cycle([(90.0, 110.0), (0.0, 110.0), (0.0, 11.0), (11.0, 11.0), (11.0, 0.0),
                                             (110.0, 0.0), (110.0, 90.0)])
    assert got["holes"] == [[20.0, 90.0, 8.2], [90.0, 20.0, 8.2], [90.0, 90.0, 8.2]]
    assert got["unplaced"] == 0


def test_a_notch_is_read_against_the_chain_of_its_own_side(tmp_path) -> None:
    """The notch's corners stand between the bottom chain's `11` (405 px) and the top chain's `20` (425 px)."""
    png = sheet_1(tmp_path, notch_x=414)
    got = PO.stitch(PO._gray(png), _outline(png), READ_1)
    assert isinstance(got, dict), got
    assert (11.0, 0.0) in got["corners"] and (11.0, 11.0) in got["corners"]


def test_holes_mid_span_and_a_misread_size_are_counted_not_placed(tmp_path) -> None:
    png = sheet_3(tmp_path)
    reading = {"top": [20, 70, 20], "bottom": [20, 70, 20], "left": [20, 70, 20], "right": [20, 70, 20],
               "holes": [{"diameter": 7.9, "count": 3}, {"diameter": 4.2, "count": 3}, {"diameter": 2.9, "count": 1},
                         {"diameter": 4.2, "count": 1}]}
    got = PO.stitch(PO._gray(png), _outline(png), reading)
    assert isinstance(got, dict), got
    assert _cycle(got["corners"]) == _cycle([(90.0, 110.0), (0.0, 110.0), (0.0, 0.0), (110.0, 0.0), (110.0, 90.0)])
    assert got["holes"] == [[20.0, 20.0, 4.2], [20.0, 90.0, 7.9], [90.0, 20.0, 7.9], [90.0, 90.0, 7.9]]
    assert got["unplaced"] == 2 and got["callouts_not_matched"] == [2.9]


def test_two_stubs_beside_a_side_are_not_its_dimension_line(tmp_path) -> None:
    png = sheet_3(tmp_path, stubs=True)
    g, o = PO._gray(png), _outline(png)
    a = PO.side_anchors(PO.side_ticks(g, o, "right"), [20, 70, 20], o.y0, o.y1)
    assert a is not None and abs(a[1][0] - RIGHT[1]) <= 3 and abs(a[2][0] - RIGHT[2]) <= 3


def test_a_size_repeated_beside_its_holes_is_not_more_holes() -> None:
    assert PO.hole_groups({"holes": [{"diameter": 4.2, "count": 3}, {"diameter": 4.2, "count": 1},
                                     {"diameter": 7.9, "count": 3}]}) == [(7.9, 3), (4.2, 3)]


def test_rings_are_sized_by_the_printed_diameter_drawn_at_one_scale() -> None:
    placed = [(0, 0, 22.0), (0, 0, 21.0), (0, 0, 23.0), (0, 0, 11.0)]
    sizes, used = PO.sized(placed, [(7.9, 3), (4.2, 3), (2.9, 1)], 0.19)
    assert sizes == [7.9, 7.9, 7.9, 4.2] and used == [7.9, 4.2]
    assert isinstance(PO.sized(placed, [(7.9, 2), (4.2, 3)], 0.19), str)        # three big rings, two printed
    assert isinstance(PO.sized(placed, [], 0.19), str)


def test_a_rectangle_is_not_this_lane_s(tmp_path, monkeypatch) -> None:
    import bend_look as BL

    img = np.full((1150, 1150), 255, np.uint8)
    cv2.rectangle(img, (X0, Y0), (X1, Y1), 0, 3)
    _chains(img)
    png = tmp_path / "rect.png"
    cv2.imwrite(str(png), img)

    async def never(*_a, **_k):
        raise AssertionError("a rectangle must not be asked about")

    monkeypatch.setattr(BL, "_ask_json", never)
    assert "corners" in asyncio.run(PO.read_outline(png))


def test_the_model_reads_the_chains_once(tmp_path, monkeypatch) -> None:
    import bend_look as BL

    calls = []

    async def fake(png, prompt, schema, name, max_tokens, *, image_b64=None):
        calls.append(name)
        return READ_1

    monkeypatch.setattr(BL, "_ask_json", fake)
    got = asyncio.run(PO.read_outline(sheet_1(tmp_path), model_size=(110.0, 121.0)))
    assert isinstance(got, dict) and len(got["holes"]) == 3 and calls == ["plate_outline_chains"]


def test_the_model_s_outline_becomes_the_placed_polygon() -> None:
    ir = {"units": "mm", "view": "front",
          "entities": [{"kind": "path", "id": "outline", "start": [0, 0], "closed": True,
                        "segments": [{"kind": "line", "to": [110, 0]}, {"kind": "line", "to": [110, 121]},
                                     {"kind": "line", "to": [0, 121]}, {"kind": "line", "to": [0, 0]}]}],
          "dimensions": [{"type": "linear", "id": "h", "value": 121, "target": "outline.h"},
                         {"type": "linear", "id": "d1", "value": 8, "target": "h1"}],
          "features": [], "ops": [{"kind": "extrude", "profile": "outline", "height": 1.6, "op": "add"}]}
    found = {"width": 110.0, "height": 110.0, "corners": [(90.0, 110.0), (0.0, 110.0), (0.0, 0.0), (110.0, 0.0),
                                                          (110.0, 90.0)],
             "holes": [[20.0, 90.0, 8.2]], "unplaced": 2, "printed_holes": 3}
    out = PO.apply_to_ir(ir, found)
    ent = out["entities"][0]
    assert ent == {"kind": "polygon", "id": "outline",
                   "points": [[90.0, 110.0], [0.0, 110.0], [0.0, 0.0], [110.0, 0.0], [110.0, 90.0]]}
    assert [f["center"] for f in out["features"]] == [[20.0, 90.0]]
    assert {d["id"]: d["target"] for d in out["dimensions"]} == {
        "d1_superseded": "", "outline_chain_w": "outline.w", "outline_chain_h": "outline.h"}
    rec = out["metadata"]["plate_from_chains"]
    assert rec["outline"] == "polygon" and rec["unplaced"] == 2 and rec["holes"] == 1 and rec["from"] == [110.0, 121.0]


def test_the_pipeline_offers_a_traced_plate_and_a_squared_off_one_to_this_lane() -> None:
    import factory_pipeline as FP

    traced = {"entities": [{"kind": "path", "id": "o", "segments": []}],
              "ops": [{"kind": "extrude", "profile": "o", "height": 1.6, "op": "add"}]}
    assert FP._one_traced_plate(traced)
    assert not FP._one_traced_plate({**traced, "ops": [*traced["ops"], {"kind": "sheet_bend"}]})
    assert not FP._one_traced_plate({**traced, "entities": [{"kind": "rect", "id": "o"}]})
    src = Path(FP.__file__).read_text(encoding="utf-8")
    assert "if found == NO_RECT_OUTLINE:" in src and "_one_traced_plate(ir_dict)" in src


def test_the_hole_is_the_outermost_ring_at_its_crossing(tmp_path) -> None:
    png = sheet_1(tmp_path, inner_ring=True)
    got = PO.stitch(PO._gray(png), _outline(png), READ_1)
    assert isinstance(got, dict) and got["holes"] == [[20.0, 90.0, 8.2], [90.0, 20.0, 8.2], [90.0, 90.0, 8.2]], got


def test_a_ring_the_transform_fits_a_little_off_is_still_found(tmp_path, monkeypatch) -> None:
    """A hand does not draw the circle the transform fits: ③'s lower Ø7.9 came back 0.82 inked, a 1.0 ring 4 px away."""
    real = cv2.HoughCircles

    def off(*args, **kwargs):
        found = real(*args, **kwargs)
        if found is None:
            return None
        shifted = found.copy()
        shifted[0, :, 0] += 4.0
        return shifted

    png = sheet_1(tmp_path)
    monkeypatch.setattr(cv2, "HoughCircles", off)
    got = PO.stitch(PO._gray(png), _outline(png), READ_1)
    assert isinstance(got, dict) and len(got["holes"]) == 3, got
