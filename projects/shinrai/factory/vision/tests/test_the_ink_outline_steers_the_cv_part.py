"""Where another lane has already traced the part, the contour lane starts from it.

MEASURED 2026-09-12 on a quotation form (部品見積依頼書): the form's drawing cell -- a
0.97-aspect rectangle whose interior the dimension lines cut into adjacent pieces --
was unioned into the "part" of an 80 x 80 flange (stated aspect 1.0, so it matched).
Every hole was then measured against that cell: seven Ø0.6 mm holes at 4..9 mm, and
the extent binder reported the plate as 2.9 x 3.1. The ink-faces sidecar beside the
same page had the flange at [0.35, 0.46, 0.65, 0.69] the whole time; nothing in the
contour lane had asked.

The prior is a box in page fractions. Candidates that overlap it count; a union of
pieces that does not overlap it is refused; a prior that matches nothing changes
nothing, and says so.
"""
from __future__ import annotations

from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

from engineering_parser.cv_live import _outline_prior  # noqa: E402
from engineering_parser.geometry_cv import detect_part_outline, extract_cv_geometry  # noqa: E402
from vector_pdf import sidecar_path, write_outline_sidecar  # noqa: E402

W, H = 1500, 2000
PART = (500, 800, 500, 500)          # x, y, w, h -- a square part inside the drawing cell


def _form(tmp: Path, *, name: str = "form.png") -> Path:
    """A quotation form: frame, title-block rows, and a drawing cell cut by dimension
    lines, with one square part drawn inside the cell."""
    img = np.full((H, W), 255, np.uint8)
    cv2.rectangle(img, (60, 60), (1440, 1940), 0, 2)             # the form frame
    for y in (200, 300, 400):                                     # title-block rows
        cv2.line(img, (60, y), (1440, y), 0, 2)
    cv2.line(img, (750, 60), (750, 400), 0, 2)                    # a column divider
    x, y, w, h = PART
    cv2.rectangle(img, (x, y), (x + w, y + h), 0, 3)              # the part
    cv2.line(img, (100, 700), (1400, 700), 0, 1)                  # dimension lines that cut
    cv2.line(img, (1200, 450), (1200, 1900), 0, 1)                #   the cell into pieces
    cv2.line(img, (x + w // 2, y - 60), (x + w // 2, y + h + 60), 0, 1)   # a centreline
    out = tmp / name
    cv2.imwrite(str(out), img)
    return out


def _part_bbox() -> tuple[float, float, float, float]:
    x, y, w, h = PART
    return (x / W, y / H, (x + w) / W, (y + h) / H)


def _is_the_part(outline) -> bool:
    x0, y0, x1, y1 = outline.px_bbox
    return abs((x1 - x0) - PART[2]) <= 14 and abs((y1 - y0) - PART[3]) <= 14


def test_the_prior_picks_the_part_out_of_the_form(tmp_path: Path) -> None:
    page = _form(tmp_path)
    outline, _rej, notes = detect_part_outline(page, expect_aspect=1.0, prior_bbox=_part_bbox())
    assert outline is not None and _is_the_part(outline), (outline and outline.px_bbox, notes)
    assert "outline_prior_used" in notes, notes


def test_a_prior_too_small_to_be_a_part_changes_nothing(tmp_path: Path) -> None:
    """A sliver is not a part; a sidecar that says so is noted and ignored."""
    page = _form(tmp_path, name="p2.png")
    with_prior = detect_part_outline(page, expect_aspect=1.0, prior_bbox=(0.01, 0.01, 0.04, 0.04))
    without = detect_part_outline(page, expect_aspect=1.0)
    assert with_prior[0] is not None and without[0] is not None
    assert with_prior[0].px_bbox == without[0].px_bbox
    assert "outline_prior_unmatched" in with_prior[2], with_prior[2]


def test_a_union_off_the_prior_is_refused(tmp_path: Path) -> None:
    """The union rule may still join the cell's pieces; it may not win over the ink."""
    page = _form(tmp_path, name="p3.png")
    outline, _rej, notes = detect_part_outline(page, expect_aspect=1.0, prior_bbox=_part_bbox())
    assert outline is not None and _is_the_part(outline), (outline.px_bbox, notes)
    assert "outline_merged_pieces" not in notes or _is_the_part(outline)


def test_the_sidecar_beside_the_page_is_the_prior(tmp_path: Path) -> None:
    page = _form(tmp_path, name="p4.png")
    assert _outline_prior(page) is None                       # no sidecar: no prior
    x, y, w, h = PART
    poly = [(x / W, y / H), ((x + w) / W, y / H), ((x + w) / W, (y + h) / H), (x / W, (y + h) / H)]
    assert write_outline_sidecar(page, poly, _part_bbox(), (W, H), source="ink_faces") is not None
    assert _outline_prior(page) == pytest.approx(_part_bbox(), abs=1e-5)
    geom = extract_cv_geometry(page, expect_aspect=1.0, prior_bbox=_outline_prior(page))
    assert geom.outline is not None and _is_the_part(geom.outline), geom.notes


def test_a_plausible_prior_nothing_matches_is_adopted(tmp_path: Path) -> None:
    """MEASURED 2026-09-12: the part's interior was cut into slivers under MIN_AREA_FRAC
    and its boundary fused with the dimension lines (best IoU 0.28); every candidate
    left was a form cell. The traced face is the outline."""
    img = np.full((H, W), 255, np.uint8)
    cv2.rectangle(img, (60, 60), (1440, 1940), 0, 2)
    for y in (200, 300, 400):
        cv2.line(img, (60, y), (1440, y), 0, 2)
    x, y, w, h = PART
    # the part drawn as a dashed outline the contour lane cannot close
    for i in range(0, w, 40):
        cv2.line(img, (x + i, y), (x + i + 20, y), 0, 3)
        cv2.line(img, (x + i, y + h), (x + i + 20, y + h), 0, 3)
        cv2.line(img, (x, y + i), (x, y + i + 20), 0, 3)
        cv2.line(img, (x + w, y + i), (x + w, y + i + 20), 0, 3)
    page = tmp_path / "p6.png"
    cv2.imwrite(str(page), img)
    outline, _rej, notes = detect_part_outline(page, expect_aspect=1.0, prior_bbox=_part_bbox())
    assert outline is not None and "outline_prior_adopted" in notes, notes
    assert outline.bbox == _part_bbox() and _is_the_part(outline)


def test_a_malformed_sidecar_is_no_prior(tmp_path: Path) -> None:
    page = _form(tmp_path, name="p5.png")
    sidecar_path(page).write_text('{"polygon": [[0,0],[1,0],[1,1]], "bbox": [0.9, 0.9, 0.2, 0.2]}',
                                  encoding="utf-8")
    assert _outline_prior(page) is None
