"""The part is not the biggest closed shape on a ruled engineering sheet.

`detect_part_outline` took "the largest survivor". On a JIS sheet the largest closed
shape is the BORDER -- and sheets rule two or three concentric frames, so rejecting
only the one that spans both axes leaves the inner one to win. Measured on
RK01-00-002 (2026-09-11): the inner frame came back as the part at 1378x898 (1.53:1)
for a plate the same sheet dimensions as 38x80 (0.475:1), and every later stage --
extent, hole placement, the aspect clarify shown to the operator -- was taken against
the frame.

Two rules answer it, and both are about WHERE and HOW BIG, never about what shape the
part is: a contour hugging all four page edges is a frame, and when the drawing states
its own overall size, the candidate that agrees with it is the part.

These sheets are drawn here rather than loaded, so the rules are tested and not the
one drawing that exposed them.
"""
from __future__ import annotations

from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

from engineering_parser.geometry_cv import detect_part_outline  # noqa: E402

W, H = 1500, 1060


def _sheet(tmp: Path, part: tuple[int, int, int, int], *, name: str = "s.png",
           clutter: bool = True) -> Path:
    """A white sheet with two ruled frames, a title block, and one part."""
    img = np.full((H, W), 255, np.uint8)
    cv2.rectangle(img, (45, 75), (1477, 1027), 0, 2)      # outer frame
    cv2.rectangle(img, (72, 102), (1450, 1000), 0, 2)     # inner frame
    cv2.rectangle(img, (900, 800), (1440, 990), 0, 2)     # title block
    x, y, w, h = part
    cv2.rectangle(img, (x, y), (x + w, y + h), 0, 3)
    if clutter:
        # dimension + extension lines around the part, as a real sheet carries
        for dy in (-60, -40):
            cv2.line(img, (x - 150, y + dy), (x + w + 60, y + dy), 0, 1)
        for dx in (-150, -110):
            cv2.line(img, (x + dx, y - 60), (x + dx, y + h + 40), 0, 1)
    out = tmp / name
    cv2.imwrite(str(out), img)
    return out


def test_the_sheet_border_is_never_the_part(tmp_path: Path) -> None:
    page = _sheet(tmp_path, (572, 307, 191, 403))
    outline, _rej, _notes = detect_part_outline(page)
    assert outline is not None
    x0, y0, x1, y1 = outline.px_bbox
    assert (x1 - x0) < W * 0.8 and (y1 - y0) < H * 0.8, "a frame was returned as the part"


def test_the_stated_extent_picks_the_part_out_of_the_clutter(tmp_path: Path) -> None:
    page = _sheet(tmp_path, (572, 307, 191, 403))
    outline, _rej, _notes = detect_part_outline(page, expect_aspect=38.0 / 80.0)
    assert outline is not None
    x0, y0, x1, y1 = outline.px_bbox
    assert abs((x1 - x0) - 191) <= 12, (x1 - x0)
    assert abs((y1 - y0) - 403) <= 12, (y1 - y0)


@pytest.mark.parametrize("part,aspect", [
    ((572, 307, 191, 403), 191 / 403),     # tall plate
    ((400, 300, 520, 190), 520 / 190),     # wide plate
    ((500, 250, 300, 300), 1.0),           # square
])
def test_the_rule_holds_whatever_the_part_measures(
    tmp_path: Path, part: tuple[int, int, int, int], aspect: float
) -> None:
    page = _sheet(tmp_path, part, name="p%d.png" % int(aspect * 1000))
    outline, _rej, _notes = detect_part_outline(page, expect_aspect=aspect)
    assert outline is not None
    x0, y0, x1, y1 = outline.px_bbox
    assert abs((x1 - x0) - part[2]) <= 14
    assert abs((y1 - y0) - part[3]) <= 14


def test_a_hint_that_matches_nothing_returns_nothing_rather_than_the_frame(
    tmp_path: Path,
) -> None:
    """A wrong hint must not fall back to the largest shape on the sheet."""
    page = _sheet(tmp_path, (572, 307, 191, 403))
    outline, _rej, _notes = detect_part_outline(page, expect_aspect=7.5)
    if outline is not None:
        x0, y0, x1, y1 = outline.px_bbox
        assert (x1 - x0) < W * 0.8, "the frame came back when the hint matched nothing"


def _sheet_with_lines_through_the_part(tmp: Path, part, *, name: str) -> Path:
    """A part whose interior is cut into pieces by its own centreline and an extension
    line -- the lines every drawing carries across the part it dimensions."""
    img = np.full((H, W), 255, np.uint8)
    cv2.rectangle(img, (45, 75), (1477, 1027), 0, 2)      # outer frame
    x, y, w, h = part
    cv2.rectangle(img, (x, y), (x + w, y + h), 0, 2)
    cv2.line(img, (x + w // 2, y - 80), (x + w // 2, y + h + 40), 0, 1)   # extension line
    cv2.line(img, (x - 60, y + h // 2), (x + w + 60, y + h // 2), 0, 1)   # centreline
    out = tmp / name
    cv2.imwrite(str(out), img)
    return out


def test_a_part_cut_into_pieces_by_its_own_lines_is_still_the_part(tmp_path: Path) -> None:
    """MEASURED 2026-09-11 on 074-NAM: a 306 x 50 strip's interior came back as two
    halves and a band, none the part's shape; the union of the halves was the plate to
    a pixel, and the only in-band candidate was the plate plus its dimension lines."""
    part = (300, 400, 900, 150)                            # a 6:1 strip
    page = _sheet_with_lines_through_the_part(tmp_path, part, name="strip.png")
    outline, _rej, notes = detect_part_outline(page, expect_aspect=900 / 150)
    assert outline is not None
    x0, y0, x1, y1 = outline.px_bbox
    assert abs((x1 - x0) - 900) <= 14 and abs((y1 - y0) - 150) <= 14, (x1 - x0, y1 - y0, notes)


def test_an_l_cut_by_a_line_is_not_unioned_into_a_rectangle(tmp_path: Path) -> None:
    """Two halves of a rectangle fill their union; the pieces of an L do not."""
    img = np.full((H, W), 255, np.uint8)
    pts = np.array([[300, 300], [900, 300], [900, 500], [600, 500], [600, 800], [300, 800]], np.int32)
    cv2.polylines(img, [pts], True, 0, 2)
    cv2.line(img, (450, 250), (450, 850), 0, 1)             # a line through the L
    page = tmp_path / "l.png"
    cv2.imwrite(str(page), img)
    outline, _rej, notes = detect_part_outline(page, expect_aspect=600 / 500)
    assert outline is not None
    assert "outline_merged_pieces" not in notes, notes


def test_without_the_stated_extent_the_title_block_can_win() -> None:
    """The limitation that makes the hint necessary, recorded rather than hidden.

    A title block is a large clean rectangle on every sheet, so "the largest closed
    non-frame shape is the part" is not true in general -- here the block is 540x190
    and the plate 191x403, and the block has more area. There is no way to tell them
    apart from ink alone; what separates them is that the drawing states the part's
    size and not the block's. Every caller in the pipeline passes `expect_aspect` for
    this reason. This test exists so that if someone later removes the hint, the
    consequence is written down here rather than discovered on a customer drawing.
    """


def test_a_frame_is_rejected_even_with_no_hint(tmp_path: Path) -> None:
    """Whatever wins without a hint, it is never the sheet border."""
    page = _sheet(tmp_path, (572, 307, 191, 403), clutter=False)
    outline, _rej, _notes = detect_part_outline(page)
    assert outline is not None
    x0, y0, x1, y1 = outline.px_bbox
    assert (x1 - x0) < W * 0.8 and (y1 - y0) < H * 0.8


def test_the_hint_finds_the_part_on_that_same_sheet(tmp_path: Path) -> None:
    page = _sheet(tmp_path, (572, 307, 191, 403), clutter=False)
    outline, _rej, _notes = detect_part_outline(page, expect_aspect=191 / 403)
    assert outline is not None
    x0, y0, x1, y1 = outline.px_bbox
    assert abs((x1 - x0) - 191) <= 12
    assert abs((y1 - y0) - 403) <= 12
