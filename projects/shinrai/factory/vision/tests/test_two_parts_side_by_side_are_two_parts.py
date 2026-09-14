"""A sheet that draws two parts draws two parts, whether or not anything numbered them.

MEASURED 2026-09-13 on 452-260702-100-KS-452 page 1, which draws two plates side by
side -- 308 x 170 and 308 x 308, `x 4` written beside each -- and numbers neither. The
part catalog is marker-driven (it joins a circled numeral to the ink nearest it), so an
unmarked sheet had nothing to catalogue and the page was read as ONE part. Both plates'
dimension chains were then bound to that one plate, which is what produced a tidy 3 x 2
grid of holes on a sheet that draws seven in a perimeter.

`detect_part_outline` already ranks every part-like contour on the page and returns the
best one. This asks the same candidates a different question: which of you are PEERS?

  * not a block of text -- a letterhead is a big clean rectangle that outranks every
    part on a fax, and what gives it away is the ink standing inside its own border;
  * not overlapping -- a candidate containing another is a frame, or the region a part
    sits in;
  * comparable in size -- a part drawn beside a part is drawn at the same scale;
  * SIDE BY SIDE, not stacked. Two views of one part are drawn vertically aligned --
    that is what an orthographic projection is -- and two separate parts are laid out
    across the sheet.

Swept over the eleven-drawing corpus, 18 pages: exactly ONE splits, and it is KS-452
page 1. The stacked rule alone accounts for three of the four would-be false splits,
all of them on 074-NAM pages 2-4, which are screenshots of a CAD dialog whose panels
are otherwise perfect part candidates.
"""
from __future__ import annotations

from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

from engineering_parser.geometry_cv import detect_parts_on_page  # noqa: E402

W, H = 1695, 2358


def _page(tmp_path: Path, boxes, *, text_block=None, name="p.png") -> Path:
    """A white page with a ruled rectangle per box, plus a few holes inside each."""
    img = np.full((H, W), 255, np.uint8)
    for (x, y, bw, bh) in boxes:
        cv2.rectangle(img, (x, y), (x + bw, y + bh), 0, 3)
        for i in range(3):
            cx = x + int(bw * (0.25 + 0.25 * i))
            cv2.circle(img, (cx, y + int(bh * 0.6)), max(4, bw // 40), 0, 2)
    if text_block:
        tx, ty, tw, th = text_block
        cv2.rectangle(img, (tx, ty), (tx + tw, ty + th), 0, 3)
        for row in range(ty + 18, ty + th - 10, 26):       # dense ruled text rows
            cv2.line(img, (tx + 8, row), (tx + tw - 8, row), 0, 9)
    out = tmp_path / name
    cv2.imwrite(str(out), img)
    return out


#: KS-452 page 1: two plates at the same height, 800 px apart, under a letterhead.
TWO_PLATES = [(179, 1208, 299, 210), (1006, 1215, 315, 308)]
LETTERHEAD = (114, 408, 1479, 500)


def test_two_plates_side_by_side_are_found(tmp_path: Path) -> None:
    parts, notes = detect_parts_on_page(_page(tmp_path, TWO_PLATES))
    assert len(parts) == 2, notes
    # Within the stroke width: the contour runs along the outside of the drawn line.
    xs = sorted(p.px_bbox[0] for p in parts)
    assert abs(xs[0] - 179) <= 4 and abs(xs[1] - 1006) <= 4, [p.px_bbox for p in parts]


def test_a_letterhead_does_not_outrank_them(tmp_path: Path) -> None:
    """The header is the biggest clean rectangle on a fax. Without the text test it is
    the page's 'largest part' and the two plates are never compared with each other."""
    page = _page(tmp_path, TWO_PLATES, text_block=LETTERHEAD, name="fax.png")
    parts, notes = detect_parts_on_page(page)
    assert len(parts) == 2, notes
    assert all(p.px_bbox[1] > 1000 for p in parts), "the header must not be a part"


def test_a_single_plate_does_not_split(tmp_path: Path) -> None:
    parts, notes = detect_parts_on_page(_page(tmp_path, [(700, 1070, 403, 503)]))
    assert parts == [], notes


def test_two_views_stacked_are_one_part(tmp_path: Path) -> None:
    """A plan above its elevation shares a width and a column. That is a projection,
    not a second part -- and it is how 074-NAM's dialog panels are laid out too."""
    stacked = [(1094, 330, 783, 489), (1094, 1005, 783, 775)]
    parts, notes = detect_parts_on_page(_page(tmp_path, stacked, name="stacked.png"))
    assert parts == [], notes


def test_a_detail_beside_a_part_is_not_a_peer(tmp_path: Path) -> None:
    """Much smaller, and side by side: a detail view or a title cell."""
    parts, notes = detect_parts_on_page(
        _page(tmp_path, [(200, 1200, 600, 600), (1100, 1300, 120, 120)], name="detail.png"))
    assert parts == [], notes


def test_a_frame_around_a_part_is_not_a_peer(tmp_path: Path) -> None:
    """The containing box is a frame, however cleanly ruled."""
    parts, notes = detect_parts_on_page(
        _page(tmp_path, [(300, 900, 900, 900), (450, 1050, 400, 400)], name="frame.png"))
    assert parts == [], notes


def test_the_parts_come_back_in_reading_order(tmp_path: Path) -> None:
    parts, _ = detect_parts_on_page(_page(tmp_path, list(reversed(TWO_PLATES)),
                                          name="order.png"))
    assert len(parts) == 2
    assert parts[0].px_bbox[0] < parts[1].px_bbox[0], "left to right"


def test_a_blank_page_is_not_a_multi_part_page(tmp_path: Path) -> None:
    blank = tmp_path / "blank.png"
    cv2.imwrite(str(blank), np.full((H, W), 255, np.uint8))
    assert detect_parts_on_page(blank)[0] == []


def test_a_missing_page_is_not_a_crash() -> None:
    assert detect_parts_on_page(None)[0] == []
    assert detect_parts_on_page(Path("no-such-page.png"))[0] == []


def test_the_child_loop_reads_each_part_of_a_split_page() -> None:
    """The detector is only worth having if the pipeline acts on it.

    Asked of the source: reaching this branch needs a multi-page document, a reader and
    a VLM, and what has to hold is that the split is ON the path -- between choosing to
    read every page and reading them -- and that each part is CROPPED, so every lane
    downstream sees one part rather than the sheet.
    """
    import ast
    import inspect
    import pathlib

    import factory_pipeline as FP

    src = pathlib.Path(inspect.getfile(FP)).read_text(encoding="utf-8")
    tree = ast.parse(src)
    names = {
        n.func.id for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    }
    assert "detect_parts_on_page" in names, "the page splitter is never called"
    assert "crop_part" in names, "a found part must be cropped before it is read"


def test_a_split_page_is_read_once_per_part() -> None:
    """One entry per part, so the child loop runs per part and the join receives
    several readings for the same page number."""
    import inspect

    import factory_pipeline as FP

    src = inspect.getsource(FP._run_factory_fugu_pipeline)
    assert "_reads[-1:] = [(index, c) for c in _crops]" in src, (
        "a split page must replace its single entry with one per part"
    )
    assert "if len(_crops) >= 2:" in src, "and only when at least two parts were cropped"


#: KS-452 page 1's two plates, normalised.
LEFT = (0.105, 0.512, 0.282, 0.601)
RIGHT = (0.593, 0.515, 0.779, 0.646)


def test_a_cropped_part_keeps_the_numbers_drawn_around_it() -> None:
    """A part's bounding box is the PART. Its dimension chains, its `x 4` and its hole
    callouts are drawn in the white around it, so a crop that stops at the outline hands
    the reader a plate with no numbers on it -- and both of KS-452's plates came back
    272 x 200, a guess, from crops containing neither `25|258|25` nor `74|80|80|74`.
    """
    import factory_pipeline as FP

    out = FP._padded_part_box(LEFT, [LEFT, RIGHT])
    assert out[0] < LEFT[0] and out[1] < LEFT[1], out
    assert out[2] > LEFT[2] and out[3] > LEFT[3], out


def test_padding_never_reaches_the_neighbour() -> None:
    """Pad far enough to swallow the peer and the split is undone: both crops show
    both plates again.

    Deliberately close together -- a gap of a third of a part against a pad of nearly a
    half -- so BOTH clamps have to hold. With a wide gap either one alone keeps them
    apart, and a broken clamp passes unnoticed.
    """
    import factory_pipeline as FP

    near_l, near_r = (0.30, 0.5, 0.45, 0.6), (0.50, 0.5, 0.65, 0.6)
    unclamped = 0.45 * (near_l[2] - near_l[0])
    assert near_r[0] - near_l[2] < 2 * unclamped, "the fixture must actually collide"

    left = FP._padded_part_box(near_l, [near_l, near_r])
    right = FP._padded_part_box(near_r, [near_l, near_r])
    assert left[2] <= right[0], (left, right)
    assert left[2] <= near_r[0] and right[0] >= near_l[2], (left, right)


def test_padding_stays_on_the_page() -> None:
    import factory_pipeline as FP

    edge = (0.0, 0.0, 0.2, 0.2)
    out = FP._padded_part_box(edge, [edge])
    assert out[0] >= 0.0 and out[1] >= 0.0, out
    assert out[2] <= 1.0 and out[3] <= 1.0, out


def test_a_lone_part_pads_freely() -> None:
    """With no peer to run into, the only limit is the page."""
    import factory_pipeline as FP

    lone = (0.4, 0.4, 0.5, 0.5)
    out = FP._padded_part_box(lone, [lone])
    assert out[0] < 0.4 and out[2] > 0.5, out
