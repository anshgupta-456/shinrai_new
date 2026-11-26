"""A plate's size and holes come from the chains printed around it and the marks drawn in it (`plate_face`).

MEASURED 2026-11-26 on KS-452 page 1: two hand-drawn plates dimensioned only by chains. The model read the first as
290 x 145 with no holes and the second with one Ø25 hole (the `25` of a chain); the page's pixels found 7 and 12 hole
marks, the model read every chain exactly off the page (twice each), and the stitch gave 308 x 170 with its 7 holes
and 308 x 308 with its 12 -- what the sheet draws.
"""
from __future__ import annotations

import asyncio
import copy
from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

import plate_face as PF  # noqa: E402

#: KS-452 page 1, the left plate, as the model read its chains off the page.
READ_A = {"top": [25, 258, 25], "bottom": [74, 80, 80, 74], "left": [145, 25], "right": [16, 80, 74],
          "hole_diameter": None}
#: ... and where its 7 holes are, in mm from the plate's left edge and from its TOP edge.
HOLES_A = [[25, 16], [25, 96], [74, 145], [154, 145], [234, 145], [283, 16], [283, 96]]
READ_B = {"top": [74, 80, 80, 74], "bottom": [25, 258, 25], "left": [74, 80, 80, 74], "right": [25, 258, 25],
          "hole_diameter": None}
HOLES_B = [[25, 74], [25, 154], [25, 234], [74, 25], [74, 283], [154, 25], [154, 283], [234, 25], [234, 283],
           [283, 74], [283, 154], [283, 234]]


def _page(tmp_path: Path, holes_mm, size_mm, *, name="page.png", box=(150, 200, 450, 400), slant=12,
          jitter=None, extra=()) -> Path:
    """A white page with the plate drawn NOT to scale in ``box`` (hand-ruled: its right side slants by ``slant`` px),
    a ring for every hole, and a dimension line above and beside it (lines only: the numbers are the model's)."""
    img = np.full((700, 700), 255, np.uint8)
    x0, y0, x1, y1 = box
    w_mm, h_mm = size_mm
    cv2.line(img, (x0, y0), (x1, y0 + 4), 0, 2)
    cv2.line(img, (x0, y1), (x1 - slant, y1 + 3), 0, 2)
    cv2.line(img, (x0, y0), (x0 + 2, y1), 0, 2)
    cv2.line(img, (x1, y0 + 4), (x1 - slant, y1 + 3), 0, 2)
    cv2.line(img, (x0 - 10, y0 - 50), (x1 + 10, y0 - 50), 0, 1)            # the chain's dimension line above
    cv2.line(img, (x1 + 60, y0 - 10), (x1 + 60, y1 + 10), 0, 1)            # ... and beside
    for i, (hx, hy) in enumerate(holes_mm):
        dx, dy = (jitter[i] if jitter else (0, 0))
        cx = int(x0 + hx / w_mm * (x1 - x0)) + dx
        cy = int(y0 + hy / h_mm * (y1 - y0)) + dy
        cv2.circle(img, (cx, cy), 8, 0, 2)
    for (cx, cy) in extra:
        cv2.circle(img, (cx, cy), 8, 0, 2)
    path = tmp_path / name
    cv2.imwrite(str(path), img)
    return path


def _found(path: Path):
    gray = PF._gray(path)
    return PF.choose_plate(gray), gray


# --- pixels -----------------------------------------------------------------------------------------------------


def test_a_hand_ruled_outline_is_found(tmp_path) -> None:
    got, _ = _found(_page(tmp_path, HOLES_A, (308, 170)))
    assert got is not None
    box, marks = got
    assert abs(box.x0 - 150) <= 4 and abs(box.y0 - 200) <= 6 and abs(box.y1 - 400) <= 6
    assert len(marks) == 7


def test_a_hole_near_a_slanted_side_is_still_a_hole(tmp_path) -> None:
    """KS-452: a leftover piece of the slanted top side was joined to the hole under it and both were removed."""
    got, _ = _found(_page(tmp_path, [[283, 16], [25, 96], [154, 145]], (308, 170), slant=16))
    assert got is not None and len(got[1]) == 3


def test_a_steeply_ruled_side_still_closes_the_outline(tmp_path) -> None:
    """KS-452's second plate: a side drifting 15 px over 290 survives the straight-line filter only as short runs."""
    got, _ = _found(_page(tmp_path, [[60, 40], [60, 120], [150, 85]], (308, 170), slant=34))
    assert got is not None and len(got[1]) == 3


def test_a_box_full_of_text_is_not_a_plate(tmp_path) -> None:
    path = _page(tmp_path, [], (308, 170))
    img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    for k in range(40):                                   # a table's glyphs: solid strokes, not rings
        x, y = 170 + (k % 10) * 26, 230 + (k // 10) * 40
        cv2.putText(img, "1", (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, 0, 2)
    cv2.circle(img, (200, 380), 8, 0, 2)
    cv2.circle(img, (400, 380), 8, 0, 2)
    cv2.imwrite(str(path), img)
    assert _found(path)[0] is None


# --- the stitch -------------------------------------------------------------------------------------------------


def _stitch(path: Path, reading, model_size=(290.0, 145.0)):
    (box, marks), gray = _found(path)
    return PF.stitch(box, marks, reading, slope=PF.side_slope(gray, box), model_size=model_size)


def test_plate_a_is_sized_and_holed_as_drawn(tmp_path) -> None:
    got = _stitch(_page(tmp_path, HOLES_A, (308, 170)), READ_A)
    assert (got["width"], got["height"]) == (308.0, 170.0)
    assert got["holes"] == sorted(HOLES_A)


def test_plate_b_twelve_holes_round_its_edge(tmp_path) -> None:
    got = _stitch(_page(tmp_path, HOLES_B, (308, 308), box=(150, 150, 450, 450)), READ_B, model_size=(308, 308))
    assert (got["width"], got["height"]) == (308.0, 308.0)
    assert got["holes"] == sorted(HOLES_B)


def test_hand_placed_marks_a_little_off_still_take_their_places(tmp_path) -> None:
    jitter = [(5, -6), (-6, 4), (4, 5), (-5, -4), (6, 3), (-4, -6), (3, 6)]
    got = _stitch(_page(tmp_path, HOLES_A, (308, 170), jitter=jitter), READ_A)
    assert got["holes"] == sorted(HOLES_A)


def test_chains_that_disagree_size_nothing(tmp_path) -> None:
    bad = {**READ_A, "top": [25, 250, 25]}                 # the clipped crop's misreading: 300 vs 308
    assert isinstance(_stitch(_page(tmp_path, HOLES_A, (308, 170)), bad), str)


def test_one_chain_alone_is_not_the_plate_s_size(tmp_path) -> None:
    """A lone chain may run between holes (4586-HT's 90): it is believed only if the model read that size too."""
    lone = {**READ_A, "bottom": []}
    assert isinstance(_stitch(_page(tmp_path, HOLES_A, (308, 170)), lone), str)
    got = _stitch(_page(tmp_path, HOLES_A, (308, 170)), lone, model_size=(308.0, 145.0))
    assert got["width"] == 308.0


def test_a_chain_read_backwards_places_nothing(tmp_path) -> None:
    backwards = {**READ_A, "right": [74, 80, 16]}
    got = _stitch(_page(tmp_path, HOLES_A, (308, 170)), backwards)
    assert got["holes"] == [] and "no printed place" in got["why_no_holes"]


def test_a_mark_nowhere_near_a_printed_place_places_nothing(tmp_path) -> None:
    got = _stitch(_page(tmp_path, HOLES_A, (308, 170), extra=[(300, 255)]), READ_A)
    assert got["holes"] == []


def test_a_mark_between_two_places_places_nothing(tmp_path) -> None:
    """Places at 100 and 120 across, a mark midway on a row where both are free: neither is clearly its place."""
    reading = {"top": [25, 75, 20, 163, 25], "bottom": [25, 75, 20, 163, 25], "left": [16, 154],
               "right": [16, 154], "hole_diameter": None}
    mid = (100 + 120) / 2 / 308 * 300 + 150
    path = _page(tmp_path, [[25, 16], [283, 16]], (308, 170), extra=[(int(round(mid)), 219)], slant=0)
    got = _stitch(path, reading)
    assert got["holes"] == []


def test_two_marks_on_one_place_place_nothing(tmp_path) -> None:
    got = _stitch(_page(tmp_path, [*HOLES_A, [100, 145]], (308, 170)), READ_A)
    assert got["holes"] == []


def test_the_size_still_comes_when_the_holes_cannot(tmp_path) -> None:
    got = _stitch(_page(tmp_path, HOLES_A, (308, 170), extra=[(300, 255)]), READ_A)
    assert (got["width"], got["height"]) == (308.0, 170.0)


def test_no_reading_no_answer(tmp_path) -> None:
    assert isinstance(_stitch(_page(tmp_path, HOLES_A, (308, 170)), None), str)


# --- the hole size ----------------------------------------------------------------------------------------------


def _ok(holes=None):
    return {"width": 308.0, "height": 170.0, "holes": holes if holes is not None else sorted(HOLES_A)}


def test_no_printed_size_places_no_holes() -> None:
    got = PF.finish(_ok(), None)
    assert got["holes"] == [] and got["why_no_holes"]


def test_holes_that_would_leave_the_plate_are_refused() -> None:
    assert PF.finish(_ok([[5, 50], [100, 50]]), 13)["holes"] == []


def test_holes_that_would_overlap_are_refused() -> None:
    assert PF.finish(_ok([[100, 50], [110, 50]]), 13)["holes"] == []


def test_a_fitting_size_is_kept() -> None:
    assert PF.finish(_ok(), 13)["diameter"] == 13.0


# --- into the IR ------------------------------------------------------------------------------------------------

IR = {
    "units": "mm", "view": "front",
    "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 290, "height": 145}],
    "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2, "op": "add"}],
    "features": [{"kind": "hole", "id": "h1", "center": [145, 72.5], "diameter": 25,
                  "position_source": "midline_default"}],
    "dimensions": [{"type": "linear", "id": "w", "value": 290, "target": "plate.w", "source": "vlm"},
                   {"type": "linear", "id": "h", "value": 145, "target": "plate.h", "source": "vlm"},
                   {"type": "linear", "id": "t", "value": 3.2, "target": "plate.t", "source": "vlm"}],
    "metadata": {},
}


def test_the_plate_takes_its_chain_size_and_its_holes() -> None:
    out = PF.apply_to_ir(copy.deepcopy(IR), {**_ok(), "diameter": 13.0, "marks": 7, "diameter_from": "sheet"})
    rect = out["entities"][0]
    assert (rect["width"], rect["height"]) == (308.0, 170.0)
    holes = [f for f in out["features"] if f["kind"] == "hole"]
    assert len(holes) == 7 and {h["diameter"] for h in holes} == {13.0}
    assert {h["position_source"] for h in holes} == {"margin_pitch_chain"}
    # y is measured up from the plate's bottom edge: 16 from the top of a 170 plate is 154
    assert [283.0, 154.0] in [h["center"] for h in holes] and [74.0, 25.0] in [h["center"] for h in holes]
    assert "h1" not in {h["id"] for h in holes}             # the guessed Ø25 is gone
    sizes = {d["target"]: d for d in out["dimensions"] if d["target"] in ("plate.w", "plate.h")}
    assert sizes["plate.w"]["value"] == 308.0 and sizes["plate.w"]["source"] == "chain_sum"
    assert out["metadata"]["plate_from_chains"]["holes"] == 7


def test_the_model_s_dimensions_of_holes_it_never_made_are_parked() -> None:
    """KS-452: ten of them made the verifier expect ~52 holes against the 42 modelled."""
    ir = copy.deepcopy(IR)
    ir["dimensions"] += [{"type": "diameter", "id": "d9", "value": 25, "target": "h9"},
                         {"type": "linear", "id": "p1", "value": 80, "target": "h1,h2"},
                         {"type": "linear", "id": "x1", "value": 74, "target": "h1.x"}]
    out = PF.apply_to_ir(ir, {**_ok(), "diameter": 13.0})
    parked = {d["id"]: d["target"] for d in out["dimensions"] if d["id"].endswith("_superseded")}
    assert parked == {"d9_superseded": "", "p1_superseded": "", "x1_superseded": ""}
    assert out["metadata"]["plate_from_chains"]["dims_superseded"] == 3
    assert {d["target"] for d in out["dimensions"] if d["id"] == "t"} == {"plate.t"}


def test_without_placed_holes_no_dimension_is_parked() -> None:
    ir = copy.deepcopy(IR)
    ir["dimensions"] += [{"type": "diameter", "id": "d9", "value": 25, "target": "h9"}]
    out = PF.apply_to_ir(ir, {**_ok(), "holes": [], "why_no_holes": "no hole size is printed"})
    assert {d["id"] for d in out["dimensions"]} >= {"d9"}


def test_a_hole_read_off_the_sheet_stays_unless_a_placed_hole_stands_on_it() -> None:
    ir = copy.deepcopy(IR)
    ir["features"] = [{"kind": "hole", "id": "h1", "center": [154, 85], "diameter": 25, "position_source": "read"},
                      {"kind": "hole", "id": "h2", "center": [25, 154], "diameter": 13, "position_source": "read"}]
    out = PF.apply_to_ir(ir, {**_ok(), "diameter": 13.0})
    ids = {f["id"] for f in out["features"]}
    assert "h1" in ids and "h2" not in ids


def test_without_a_size_only_the_plate_changes() -> None:
    out = PF.apply_to_ir(copy.deepcopy(IR), {**_ok(), "holes": [], "why_no_holes": "no hole size is printed"})
    assert out["features"] == IR["features"]
    assert out["entities"][0]["width"] == 308.0
    assert out["metadata"]["plate_from_chains"]["why_no_holes"]


def test_the_input_is_not_changed() -> None:
    ir = copy.deepcopy(IR)
    PF.apply_to_ir(ir, {**_ok(), "diameter": 13.0})
    assert ir == IR


def test_two_rectangles_are_left_alone() -> None:
    ir = copy.deepcopy(IR)
    ir["entities"].append({"kind": "rect", "id": "tab", "corner": [400, 0], "width": 40, "height": 40})
    assert PF.apply_to_ir(ir, {**_ok(), "diameter": 13.0}) is ir


# --- end to end, the model stubbed ------------------------------------------------------------------------------


def test_the_chains_are_read_off_the_page_and_the_size_off_the_sheet(tmp_path, monkeypatch) -> None:
    """A part crop's chains are cropped from the PAGE (the crop can cut them), and a size printed nowhere in the
    crop is asked of the whole sheet."""
    import bend_look as BL

    sheet = _page(tmp_path, HOLES_A, (308, 170), name="sheet.png")
    full = cv2.imread(str(sheet), cv2.IMREAD_GRAYSCALE)
    crop = tmp_path / "crop.png"
    cv2.imwrite(str(crop), full[100:600, 50:650])            # the part crop, origin (50, 100)
    asked = []

    sizes = []

    async def fake(png, prompt, schema, name, max_tokens, *, image_b64=None):
        asked.append((Path(png).name, name, image_b64 is not None))
        if image_b64:
            import base64
            import io

            from PIL import Image

            sizes.append(Image.open(io.BytesIO(base64.b64decode(image_b64))).size)
        return READ_A if name == "plate_chains" else {"hole_diameter": 13}

    monkeypatch.setattr(BL, "_ask_json", fake)
    got = asyncio.run(PF.read_plate(crop, sheet=sheet, origin=(50, 100), model_size=(290.0, 145.0)))
    assert got["holes"] == sorted(HOLES_A) and got["diameter"] == 13.0 and got["diameter_from"] == "sheet"
    assert asked == [("crop.png", "plate_chains", True), ("sheet.png", "hole_size", False)]
    # cropped from the page around the plate (630 px wide), not from the part crop (580 at most)
    assert sizes and sizes[0][0] > 600


def test_a_size_printed_by_the_plate_is_not_asked_again(tmp_path, monkeypatch) -> None:
    import bend_look as BL

    page = _page(tmp_path, HOLES_A, (308, 170))
    asked = []

    async def fake(png, prompt, schema, name, max_tokens, *, image_b64=None):
        asked.append(name)
        return {**READ_A, "hole_diameter": 13}

    monkeypatch.setattr(BL, "_ask_json", fake)
    got = asyncio.run(PF.read_plate(page, sheet=page, model_size=(290.0, 145.0)))
    assert got["diameter"] == 13.0 and asked == ["plate_chains"]


def test_the_switch_turns_it_off(monkeypatch) -> None:
    monkeypatch.setenv("FACTORY_PLATE_CHAINS", "0")
    assert PF.plate_chains_enabled() is False
