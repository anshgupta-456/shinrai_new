"""§4.2 2c — the contact sheet must not destroy the resolution it exists to buy.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The single-row layout was wrong twice over, and both faults were invisible:

  * the tallest tile set the height of the whole strip, so 75% of the sheet was
    padding -- 13.8 Mpx of crops became 55.6 Mpx of image;
  * the strip was 36,723 px long, and an OCR server resizes whatever it is sent
    so its long side fits `det_limit_side_len` (2880 here). The server therefore
    scaled it by 0.08x, so `t13_tight_x3` delivered a net 0.24x DOWNSCALE.

The upscale rungs are the ones that exist to make a missed callout readable.
They were making it less readable, which is why they kept coming back empty.
"""
from __future__ import annotations

import numpy as np

from drawing_pipeline.ocr.region_refiner import MAX_SIDE, contact_sheets
from drawing_pipeline.ocr.treatments import compose_contact_sheets


def _sizes(n, w, h):
    return tuple((w, h) for _ in range(n))


def test_no_sheet_exceeds_the_detectors_own_limit():
    """The bound is not arbitrary: it is the limit the server resizes to, so a
    sheet within it is read at the resolution it was built at.

    The tile set is deliberately far larger than one sheet can hold -- 120 tiles
    of 600x600 is 43 Mpx against a 2880 square's 8.3 -- so this exercises BOTH
    guards. An earlier version used tiles that fitted in a single sheet, so
    removing the bound entirely left it green.
    """
    sizes = _sizes(120, 600, 600)
    sheets = contact_sheets(sizes)
    assert len(sheets) > 1, "this case must actually split"
    for sheet in sheets:
        assert max(sheet["width"], sheet["height"]) <= MAX_SIDE, (
            sheet["width"],
            sheet["height"],
        )
    placed = sorted(t["index"] for s in sheets for t in s["tiles"])
    assert placed == list(range(120)), "nothing lost in the split"


def test_every_tile_is_placed_exactly_once_and_in_order():
    """Splitting across sheets must not drop, duplicate or reorder a region."""
    sheets = contact_sheets(_sizes(55, 400, 90))
    placed = [tile["index"] for sheet in sheets for tile in sheet["tiles"]]
    assert placed == list(range(55))


def test_indices_stay_global_across_sheets():
    """A tile is found by the same lookup whichever sheet it landed on, which is
    what lets the answers be merged back into one reading per rung."""
    sheets = contact_sheets(_sizes(80, 700, 700))
    assert len(sheets) > 1, "this case must actually split"
    highest = max(tile["index"] for tile in sheets[-1]["tiles"])
    assert highest == 79


def test_tiles_never_overlap():
    """Two crops sharing pixels would read as one string."""
    sheets = contact_sheets(_sizes(40, 300, 120))
    for sheet in sheets:
        boxes = [
            (t["x"], t["y"], t["x"] + t["w"], t["y"] + t["h"]) for t in sheet["tiles"]
        ]
        for i, a in enumerate(boxes):
            for b in boxes[i + 1 :]:
                overlap = min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(
                    a[1], b[1]
                )
                assert not overlap, (a, b)


def _page_like_sizes():
    """Crop sizes with a real page's spread: mostly short text lines, a few
    tall blocks. Measured from `596-BIN` at the x3 rung."""
    short = tuple((90 + (i * 37) % 500, 60 + (i * 13) % 40) for i in range(48))
    tall = ((700, 1260), (420, 900), (300, 640))
    return short + tall


def test_packing_wastes_far_less_than_one_row():
    """13.8 Mpx of crops became 55.6 Mpx as a single row, because the tallest
    tile set the height of every column. Measured on the real page after this
    change: packed is 1.2x the ink where one row was 4.0x."""
    sizes = _page_like_sizes()
    ink = sum(w * h for w, h in sizes)
    packed = sum(s["width"] * s["height"] for s in contact_sheets(sizes))
    one_row = (sum(w + 16 for w, _ in sizes) - 16) * max(h for _, h in sizes)

    assert packed < one_row / 3, (packed, one_row)
    assert packed < ink * 2.0, f"packed {packed / ink:.1f}x the ink"


def test_the_worst_case_is_recorded_rather_than_pretended_away():
    """Stacking is not optimal either, and this is where it is weakest.

    One very WIDE tile among many narrow ones: every row is padded out to the
    widest tile, so the sheet is mostly white. It is the old single-row fault
    transposed -- there the tallest tile set every column's height, here the
    widest sets every row's width.

    Measured on the real page it is ~3.8x the ink (9.9 Mpx of sheet for ~2.6 Mpx
    of crops) against shelf packing's 1.2x. That cost is paid deliberately:
    shelf packing was cheaper and Unlimited-OCR read 6 of 34 tiles on it, where
    stacked it reads 23 -- see `contact_sheets`. Recorded so the number is known
    rather than discovered later.
    """
    sizes = tuple((40, 40) for _ in range(40)) + ((1200, 40),)
    ink = sum(w * h for w, h in sizes)
    packed = sum(s["width"] * s["height"] for s in contact_sheets(sizes))

    assert 15.0 < packed / ink < 30.0, f"worst case moved: {packed / ink:.1f}x"


def test_the_uniform_width_case_is_now_cheap():
    """The case that used to be shelf packing's worst is stacking's best.

    40 short tiles and one very tall one, all the same width: shelf packing put
    the short ones on the tall tile's shelf and wasted it (~4.8x the ink).
    Stacked, nothing is padded at all.
    """
    sizes = tuple((300, 40) for _ in range(40)) + ((300, 1200),)
    ink = sum(w * h for w, h in sizes)
    packed = sum(s["width"] * s["height"] for s in contact_sheets(sizes))

    assert packed / ink < 1.5, f"{packed / ink:.1f}x the ink"


def test_a_tall_tile_does_not_set_the_height_of_every_column():
    """The specific fault: one 1200 px tile made all 40 short tiles 1200 tall."""
    sizes = tuple((200, 30) for _ in range(30)) + ((200, 1200),)
    sheets = contact_sheets(sizes)
    short = [t for s in sheets for t in s["tiles"] if t["h"] == 30]
    assert len(short) == 30
    rows = {t["y"] for t in short}
    assert len(rows) >= 1
    assert sum(s["height"] for s in sheets) < 1200 * 4


def test_composing_paints_each_crop_into_its_own_tile():
    """Geometry is not enough -- the pixels must land where the layout says."""
    crops = tuple(
        np.full((20, 30), value, dtype=np.uint8) for value in (0, 60, 120, 180)
    )
    sheets = compose_contact_sheets(crops, separator=8)
    assert len(sheets) == 1
    sheet = sheets[0]
    for tile, crop in zip(sheet["tiles"], crops):
        patch = sheet["image"][
            tile["y"] : tile["y"] + tile["h"], tile["x"] : tile["x"] + tile["w"]
        ]
        assert np.array_equal(patch, crop), tile["index"]


def test_an_empty_rung_composes_to_nothing_rather_than_crashing():
    """ESRGAN and SwinIR are undeployed here, so their crops are zero-sized."""
    sheets = compose_contact_sheets(tuple(np.zeros((0, 0), np.uint8) for _ in range(3)))
    assert all(sheet["image"].size == 0 for sheet in sheets)


def test_the_layout_is_deterministic():
    sizes = _sizes(37, 350, 80)
    assert contact_sheets(sizes) == contact_sheets(sizes)


def test_every_tile_is_on_its_own_row():
    """THE property the layout exists for.

    Unlimited-OCR is a generative DOCUMENT model. Handed a shelf-packed collage
    it read 6 of 34 tiles; handed one tile per row -- a page of 'lines' -- it
    read 23, more than PaddleOCR covers, with Paddle unchanged at 20. If two
    tiles ever share a row this is a collage again and that win is gone.
    """
    sizes = tuple((40 + i * 7, 30 + (i % 5) * 4) for i in range(24))
    for sheet in contact_sheets(sizes):
        rows = [t["y"] for t in sheet["tiles"]]
        assert len(rows) == len(set(rows)), "two tiles share a row"
        assert all(t["x"] == 0 for t in sheet["tiles"]), "a tile is not left-aligned"


def test_tiles_keep_index_order_down_the_page():
    """Index order is what was measured best; width-grouping dropped UOCR to
    13/34. A reordering would silently undo that."""
    sizes = tuple((300 - i * 5, 20 + i) for i in range(20))
    seen = [t["index"] for s in contact_sheets(sizes) for t in s["tiles"]]
    assert seen == sorted(seen), "tiles were reordered"
    ys = [t["y"] for s in contact_sheets(sizes) for t in s["tiles"]]
    assert ys == sorted(ys) or len(contact_sheets(sizes)) > 1


def test_each_sheet_starts_again_at_its_own_top():
    """`y` is per sheet, not global.

    When a sheet fills and the next begins, the running offset must go back to
    zero. Left global, every tile after the first sheet is placed below its own
    canvas -- painted nowhere, read by nobody -- and the sheet reports a height
    far past the detector's limit. A mutation removing the reset survived the
    first version of these tests, so it is pinned explicitly.
    """
    sizes = tuple((100, 200) for _ in range(40))
    sheets = contact_sheets(sizes)

    assert len(sheets) > 1, "this fixture must actually spill onto more sheets"
    for sheet in sheets:
        tops = [t["y"] for t in sheet["tiles"]]
        assert min(tops) == 0, f"sheet starts at y={min(tops)}, not its own top"
        assert sheet["height"] <= 2880, f"sheet is {sheet['height']} px tall"
        for tile in sheet["tiles"]:
            assert tile["y"] + tile["h"] <= sheet["height"], "tile falls off the canvas"
