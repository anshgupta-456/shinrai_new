"""A bar's holes are read from its face view: its pixels count and order them, a cropped reading numbers them.

MEASURED 2026-11-26 on 452-260702-100-KS-452 page 2 (live model, twice per setting): the Z bar's face view
draws 16 Ø13 holes in two staggered rows. Shown the whole page shrunk to 1600 px the model counted 12; shown
only the face view at the page's own resolution it read both chains exactly and counted 16; enlarged 2x it
counted 14. On the real page the pixels found the box, its bend line and exactly the 16 marks, the stitch put
every hole where the drawing does (lower, upper, upper, lower in each group of four), and the box's
td-compile cut exactly 16 x π·6.5²·3.2 mm³ out of the bar. The drawing here is a synthetic copy of that view
(no customer sheet in the repository).
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import bar_face as BF  # noqa: E402
import bend_look as BL  # noqa: E402
import factory_pipeline as FP  # noqa: E402
from factory_kernel.bend_build import form_bar_from_section  # noqa: E402

ALONG = [25, 49, 160, 49, 650, 49, 160, 49, 650, 49, 160, 49, 200, 49, 160, 49, 25]
ACROSS = [20, 49, 56, 70]
UPPER = [74, 234, 982, 1142, 1890, 2050, 2348, 2508]
LOWER = [25, 283, 933, 1191, 1841, 2099, 2299, 2557]
Z = {"legs": [70.0, 69.7, 128.2], "turns_deg": [-90.0, 90.0], "start_deg": 90.0, "thickness": 3.2,
     "length": 2582.0, "looks_like": "Z", "length_from": "chain", "legs_from": "letter_and_numbers"}
NUMBERS = {"along": ALONG, "across": ACROSS, "count": 16}
#: What the whole-page question answered on KS-452 page 2 (live): holes yes, size right, the rest wrong.
PAGE_ANSWER = {"has_holes": True, "hole_diameter_mm": 13, "hole_count": 12, "face_width_mm": 70,
               "to_bend_edge_mm": 20, "to_free_edge_mm": 50, "positions_chain_mm": ALONG}


def _px(z: float) -> int:
    """Where the drawn view puts a position along the bar (roughly proportional, as a fax is)."""
    return int(100 + z / 2582 * 1400)


def _page(tmp_path: Path, *, skew_deg: float = 0.0, specks: bool = True, holes: bool = True,
          legend: bool = False) -> Path:
    img = np.full((2400, 1700), 255, np.uint8)
    # a page header and a text table: long boxes too, full of glyphs
    cv2.rectangle(img, (120, 150), (1590, 250), 0, 3)
    cv2.putText(img, "MAIL SHEET", (450, 230), cv2.FONT_HERSHEY_SIMPLEX, 3, 0, 8)
    cv2.rectangle(img, (120, 380), (1590, 900), 0, 3)
    for y in range(450, 900, 70):
        cv2.line(img, (120, y), (1590, y), 0, 2)
        cv2.putText(img, "info@metalman21.com", (140, y - 14), cv2.FONT_HERSHEY_SIMPLEX, 1.6, 0, 3)
        cv2.putText(img, "Tel 048 299 3396", (950, y - 14), cv2.FONT_HERSHEY_SIMPLEX, 1.6, 0, 3)
    # the face view: its box, its bend line and the dashed line under it
    cv2.rectangle(img, (100, 1560), (1500, 1720), 0, 3)
    cv2.line(img, (100, 1675), (1500, 1675), 0, 3)
    for x in range(110, 1480, 30):
        cv2.line(img, (x, 1688), (x + 12, 1688), 0, 3)
    # the chain along it, above, and the chain across it, beyond its right end
    cv2.line(img, (60, 1530), (1520, 1530), 0, 2)
    at = 0
    for v in [0] + ALONG:
        at += v
        cv2.line(img, (_px(at), 1522), (_px(at), 1538), 0, 2)
    cv2.line(img, (1545, 1552), (1545, 1728), 0, 2)
    if holes:
        for z in UPPER:
            cv2.circle(img, (_px(z), 1580), 6, 0, 2)
        for z in LOWER:
            cv2.circle(img, (_px(z), 1615), 6, 0, 2)
    if specks:
        for x, y in ((700, 1640), (1250, 1650), (300, 1600)):
            cv2.circle(img, (x, y), 2, 0, -1)        # 5 px, as a fax's specks are
    if legend:                                          # a long box with marks bunched at one end
        cv2.rectangle(img, (100, 2000), (1500, 2160), 0, 3)
        for x in (140, 185, 230):
            cv2.circle(img, (x, 2080), 6, 0, 2)
    if skew_deg:
        m = cv2.getRotationMatrix2D((850, 1200), skew_deg, 1.0)
        img = cv2.warpAffine(img, m, (1700, 2400), borderValue=255)
    out = tmp_path / "p.png"
    cv2.imwrite(str(out), img)
    return out


def _stitched(png: Path, numbers=NUMBERS, *, diameter=13.0, facts=Z):
    gray = BF._gray(png)
    face, marks = BF.choose_face_view(gray)
    return BF.stitch(face, marks, numbers, facts, diameter=diameter, mark_size=BF._mark_size(gray, face, marks),
                     slope=BF.side_slope(gray, face))


# ---- the pixels -----------------------------------------------------------------------------------------

def test_the_face_view_is_the_box_with_holes_not_the_header_or_the_table(tmp_path) -> None:
    face, marks = BF.choose_face_view(BF._gray(_page(tmp_path)))
    assert abs(face.x0 - 100) <= 4 and abs(face.y0 - 1560) <= 4 and abs(face.y1 - 1720) <= 4
    assert len(marks) == 16
    assert len(face.inner_lines) == 1 and abs(face.inner_lines[0] - 1675) <= 4


def test_a_dimension_line_beyond_the_end_is_not_the_end(tmp_path) -> None:
    face, _ = BF.choose_face_view(BF._gray(_page(tmp_path)))
    assert abs(face.x1 - 1500) <= 4


def test_specks_and_dashes_are_not_holes(tmp_path) -> None:
    _face, marks = BF.choose_face_view(BF._gray(_page(tmp_path)))
    assert all(abs(y - 1580) <= 3 or abs(y - 1615) <= 3 for _x, y in marks)


def test_a_box_with_no_holes_is_no_face_view(tmp_path) -> None:
    assert BF.choose_face_view(BF._gray(_page(tmp_path, holes=False))) is None


# ---- the stitch -----------------------------------------------------------------------------------------

def test_the_stitch_places_each_hole_where_the_chains_say(tmp_path) -> None:
    got = _stitched(_page(tmp_path))
    assert isinstance(got, dict), got
    assert [r["from_top"] for r in got["rows"]] == [20.0, 69.0]
    assert got["rows"][0]["z"] == [float(v) for v in UPPER]
    assert got["rows"][1]["z"] == [float(v) for v in LOWER]
    assert got["count"] == 16 and got["model_count"] == 16 and got["chain_from"] == "chain"


def test_a_skewed_page_still_gives_two_rows_of_eight(tmp_path) -> None:
    got = _stitched(_page(tmp_path, skew_deg=1.0))
    assert isinstance(got, dict), got
    assert [len(r["z"]) for r in got["rows"]] == [8, 8]


def test_a_chain_that_needs_another_count_places_nothing(tmp_path) -> None:
    short = dict(NUMBERS, along=ALONG[:-2] + [ALONG[-2] + ALONG[-1]])
    assert isinstance(_stitched(_page(tmp_path), short), str)


def test_a_chain_across_that_is_not_the_sections_height_places_nothing(tmp_path) -> None:
    assert isinstance(_stitched(_page(tmp_path), dict(NUMBERS, across=[20, 49, 56, 60])), str)


def test_rows_with_no_printed_heights_in_order_place_nothing(tmp_path) -> None:
    png = _page(tmp_path)
    assert isinstance(_stitched(png, dict(NUMBERS, across=[125, 70])), str)       # one height, two rows
    assert isinstance(_stitched(png, dict(NUMBERS, across=[100, 50, 45])), str)   # heights far from both rows


def test_two_rows_never_share_one_printed_height(tmp_path) -> None:
    # both rows sit nearest the 40 mm height; the next one (125) is too far for the lower row
    assert isinstance(_stitched(_page(tmp_path), dict(NUMBERS, across=[40, 85, 70])), str)


def test_marks_bunched_at_one_end_of_a_box_are_no_face_view(tmp_path) -> None:
    face, marks = BF.choose_face_view(BF._gray(_page(tmp_path, legend=True)))
    assert abs(face.y0 - 1560) <= 4 and len(marks) == 16
    assert BF.choose_face_view(BF._gray(_page(tmp_path, legend=True, holes=False))) is None


def test_no_size_or_holes_that_would_overlap_place_nothing(tmp_path) -> None:
    assert isinstance(_stitched(_page(tmp_path), diameter=None), str)
    assert isinstance(_stitched(_page(tmp_path), diameter=80.0), str)


def test_the_models_count_is_recorded_never_used(tmp_path) -> None:
    got = _stitched(_page(tmp_path), dict(NUMBERS, count=12))
    assert got["count"] == 16 and got["model_count"] == 12


# ---- the kernel -----------------------------------------------------------------------------------------

def _rows(*rows):
    return {"rows": [{"from_top": h, "z": z} for h, z in rows], "diameter": 13.0, "chain_from": "chain"}


def test_each_row_goes_through_the_leg_at_its_height() -> None:
    out = form_bar_from_section({"entities": []}, Z, holes=_rows((20.0, UPPER), (69.0, LOWER)))
    cuts = out["side_cuts"]
    assert len(cuts) == 16 and {c["plane"] for c in cuts} == {"yz"} and {c["offset"] for c in cuts} == {66.5}
    assert sorted({c["center"][0] for c in cuts}) == [126.0, 175.0]
    rec = out["metadata"]["section_read_by_model"]
    assert rec["holes_placed"] == 16 and rec["holes_rows"] == 2 and rec["holes_from"] == "face_view_pixels"


def test_a_row_no_vertical_leg_holds_places_nothing_at_all() -> None:
    # 128 mm from the top is the web of the Z (y 67): one bad row, and the good one is not placed either
    out = form_bar_from_section({"entities": []}, Z, holes=_rows((20.0, UPPER), (128.0, LOWER)))
    assert out["side_cuts"] == []
    assert "no vertical leg" in out["metadata"]["section_read_by_model"]["holes_refused"]


def test_two_walls_at_one_height_place_nothing() -> None:
    channel = {"legs": [50.0, 60.0, 50.0], "turns_deg": [90.0, 90.0], "start_deg": -90.0, "thickness": 3.2,
               "length": 2000.0, "looks_like": "U", "length_from": "printed"}
    out = form_bar_from_section({"entities": []}, channel, holes=_rows((20.0, [100.0, 300.0])))
    assert out["side_cuts"] == []
    assert "two legs" in out["metadata"]["section_read_by_model"]["holes_refused"]


def test_the_operator_is_told_the_holes_were_counted_from_the_pixels() -> None:
    from factory_kernel.standing_notes import standing_notes

    out = form_bar_from_section({"entities": []}, Z, holes=_rows((20.0, UPPER), (69.0, LOWER)))
    note = {n["code"]: n for n in standing_notes(out)}["section_read_by_model_note"]
    assert "16 hole(s) in 2 row(s)" in note["message_en"] and "pixels" in note["message_en"]
    assert "16 個（2 列）" in note["message_ja"]


# ---- the hook -------------------------------------------------------------------------------------------

def _strip_650() -> dict:
    return {"units": "mm", "view": "front",
            "entities": [{"kind": "rect", "id": "plate2", "corner": [0, 0], "width": 650.0, "height": 20.0}],
            "ops": [{"kind": "extrude", "profile": "plate2", "height": 25.0, "op": "add"}],
            "features": [], "dimensions": [], "clarify": [], "metadata": {}}


def _hook(monkeypatch, *, page_answer=PAGE_ANSWER, asked=None):
    async def none(*_a, **_k):
        return None

    async def section(png):
        return dict(Z)

    async def holes(png, facts):
        return page_answer

    async def ask_json(png, prompt, schema, name, max_tokens, *, image_b64=None):
        if asked is not None:
            asked.append((name, image_b64 is not None))
        return dict(NUMBERS) if name == "face_numbers" else None

    monkeypatch.setattr(BL, "ask_bend_structure", none)
    monkeypatch.setattr(BL, "ask_section", section)
    monkeypatch.setattr(BL, "ask_bar_holes_answer", holes)
    monkeypatch.setattr(BL, "_ask_json", ask_json)


def test_the_hook_reads_the_face_view_when_the_page_reading_cannot_place_the_holes(monkeypatch, tmp_path) -> None:
    asked: list = []
    _hook(monkeypatch, asked=asked)
    out = asyncio.run(FP._bend_from_look(_strip_650(), page=_page(tmp_path), text="", seen_bent=True))
    assert out is not None and len(out["side_cuts"]) == 16
    assert asked == [("face_numbers", True)]                 # one question, about the CROP


def test_without_holes_drawn_the_face_view_is_not_read(monkeypatch, tmp_path) -> None:
    asked: list = []
    _hook(monkeypatch, page_answer=dict(PAGE_ANSWER, has_holes=False), asked=asked)
    out = asyncio.run(FP._bend_from_look(_strip_650(), page=_page(tmp_path), text="", seen_bent=True))
    assert out is not None and out["side_cuts"] == [] and asked == []


def test_the_switch_turns_the_face_view_reading_off(monkeypatch, tmp_path) -> None:
    asked: list = []
    _hook(monkeypatch, asked=asked)
    monkeypatch.setenv("FACTORY_FACE_VIEW_STITCH", "0")
    out = asyncio.run(FP._bend_from_look(_strip_650(), page=_page(tmp_path), text="", seen_bent=True))
    assert out is not None and out["side_cuts"] == [] and asked == []
