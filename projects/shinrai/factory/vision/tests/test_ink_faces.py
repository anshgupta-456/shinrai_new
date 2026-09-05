"""ink_faces — the outline is the face the thick lines enclose, and thin lines cannot
join it or split it.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

import reprojection_masks  # noqa: E402
import vector_pdf as vpdf  # noqa: E402
from engineering_parser import ink_faces  # noqa: E402
from factory_kernel.ir import parse_sketch_ir  # noqa: E402

THICK, THIN = 4, 1


def _blank(w=1200, h=800):
    return np.full((h, w), 255, dtype=np.uint8)


def _busy_sheet(tmp_path: Path, *, thick_frame=False) -> Path:
    """A 300 x 400 px part drawn THICK, with everything a real sheet adds THIN: a frame,
    a leader touching the outline, a feature dimension drawn across the inside, outer
    dimension rows with extension lines, and text-like blobs."""
    page = _blank()
    cv2.rectangle(page, (20, 20), (1179, 779), 0, THICK if thick_frame else THIN)  # frame
    cv2.rectangle(page, (300, 200), (600, 600), 0, THICK)                          # the part
    cv2.line(page, (600, 300), (760, 260), 0, THIN)                                # leader touching it
    cv2.line(page, (300, 400), (600, 400), 0, THIN)                                # a dimension INSIDE
    cv2.line(page, (300, 640), (600, 640), 0, THIN)                                # width dimension row
    cv2.line(page, (300, 600), (300, 660), 0, THIN)                                # extension lines
    cv2.line(page, (600, 600), (600, 660), 0, THIN)
    cv2.line(page, (250, 200), (250, 600), 0, THIN)                                # height dimension row
    for x in (420, 436, 452):                                                       # "text"
        cv2.rectangle(page, (x, 650), (x + 8, 662), 0, THIN)
    out = tmp_path / "page-1.png"
    cv2.imwrite(str(out), page)
    return out


def test_thin_lines_neither_join_nor_split_the_part(tmp_path):
    face, notes = ink_faces.part_face(_busy_sheet(tmp_path), dpi=200)
    assert face is not None, notes
    assert face.corner_count == 4, (face.corner_count, notes)
    x0, y0, x1, y1 = face.px_bbox
    # the face is the INNER edge of a 4 px stroke, so within the stroke of the drawn rect
    assert abs(x0 - 300) <= THICK + 1 and abs(x1 - 600) <= THICK + 1
    assert abs(y0 - 200) <= THICK + 1 and abs(y1 - 600) <= THICK + 1
    assert abs(face.aspect - 0.75) < 0.03
    assert face.holes == []


def test_a_thick_frame_is_not_the_part(tmp_path):
    face, notes = ink_faces.part_face(_busy_sheet(tmp_path, thick_frame=True), dpi=200)
    assert face is not None, notes
    assert abs(face.aspect - 0.75) < 0.03, "the inside of the frame was rejected as too large"


def test_an_l_bracket_keeps_its_six_corners(tmp_path):
    page = _blank()
    pts = np.array([[300, 200], [700, 200], [700, 350], [450, 350], [450, 650], [300, 650]], dtype=np.int32)
    cv2.polylines(page, [pts], True, 0, THICK)
    cv2.line(page, (450, 350), (700, 500), 0, THIN)  # a thin leader across the notch
    out = tmp_path / "l.png"
    cv2.imwrite(str(out), page)
    face, notes = ink_faces.part_face(out, dpi=200)
    assert face is not None, notes
    assert face.corner_count == 6, (face.corner_count, notes)


def test_a_thick_circle_inside_is_a_hole_candidate(tmp_path):
    page = _blank()
    cv2.rectangle(page, (300, 200), (700, 600), 0, THICK)
    cv2.circle(page, (500, 400), 40, 0, THICK)
    cv2.rectangle(page, (330, 230), (360, 260), 0, THIN)  # a thin square: not a hole
    out = tmp_path / "h.png"
    cv2.imwrite(str(out), page)
    face, notes = ink_faces.part_face(out, dpi=200)
    assert face is not None, notes
    assert len(face.holes) == 1, notes
    hole = face.holes[0]
    assert abs(hole.center[0] * 1200 - 500) < 3 and abs(hole.center[1] * 800 - 400) < 3
    assert 34 <= hole.radius_px <= 40  # inner edge of a 4 px stroke on r = 40


def test_a_one_weight_sketch_yields_nothing_and_says_why(tmp_path):
    page = _blank()
    cv2.rectangle(page, (300, 200), (700, 600), 0, THIN)
    out = tmp_path / "thin.png"
    cv2.imwrite(str(out), page)
    face, notes = ink_faces.part_face(out, dpi=200)
    assert face is None and "no_thick_ink" in notes


def test_an_open_outline_is_not_a_face(tmp_path):
    page = _blank()
    cv2.line(page, (300, 200), (700, 200), 0, THICK)
    cv2.line(page, (700, 200), (700, 600), 0, THICK)
    cv2.line(page, (700, 600), (300, 600), 0, THICK)   # left side missing: not watertight
    out = tmp_path / "open.png"
    cv2.imwrite(str(out), page)
    face, notes = ink_faces.part_face(out, dpi=200)
    assert face is None and "no_part_face" in notes
    # An open outline encloses nothing at all — the premise failed, and the note has to
    # say so, because the fix for this is not the fix for a face the band rejected.
    assert "no_enclosed_candidate" in notes


def test_a_face_the_band_rejects_is_not_the_same_refusal_as_no_face(tmp_path):
    """A part too small for the floor still ENCLOSES a face — that is a threshold, not a
    premise failure, and 13 of 48 real misses are this kind. The two must be told apart.
    """
    page = _blank()
    # 60 x 60 px on a 1200 x 800 page = 0.00375 of it, under MIN_FACE_FRAC (0.012) and
    # over HOLE_MIN_FRAC, so it reaches the band as a candidate and is refused there.
    cv2.rectangle(page, (300, 200), (360, 260), 0, THICK)
    out = tmp_path / "small.png"
    cv2.imwrite(str(out), page)
    face, notes = ink_faces.part_face(out, dpi=200)
    assert face is None and "no_part_face" in notes
    below = [n for n in notes if n.startswith("below_band(")]
    assert below, notes
    assert "no_enclosed_candidate" not in notes
    # the note carries the number the floor would have to move to, not just a verdict
    best = float(below[0].split("best=")[1].rstrip(")"))
    assert 0.0 < best < ink_faces.MIN_FACE_FRAC


def test_unreadable_and_missing_pages_are_notes(tmp_path):
    bogus = tmp_path / "x.png"
    bogus.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 8)
    assert ink_faces.part_face(bogus)[0] is None
    assert ink_faces.part_face(tmp_path / "nope.png")[1] == ["no_image"]


def test_the_face_feeds_the_reprojection_mask_through_the_sidecar(tmp_path):
    page = _busy_sheet(tmp_path)
    face, _ = ink_faces.part_face(page, dpi=200)
    assert face is not None
    assert vpdf.write_outline_sidecar(
        page, face.polygon, face.bbox, (float(face.page_px[0]), float(face.page_px[1])), source="ink_faces"
    )
    assert vpdf.read_outline_sidecar(page)["source"] == "ink_faces"

    def plate(w, h):
        return parse_sketch_ir({
            "units": "mm", "view": "front",
            "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": w, "height": h}],
            "dimensions": [], "features": [],
            "ops": [{"kind": "extrude", "profile": "plate", "height": 6}],
        }).ir

    right = reprojection_masks.reprojection_report(plate(495, 660), page)
    wrong = reprojection_masks.reprojection_report(plate(660, 495), page)
    assert right is not None and right.ok and right.min_iou > 0.95, right
    assert wrong is not None and not wrong.ok


def test_pipeline_a_binds_against_the_face_outline(tmp_path, monkeypatch):
    """The busy sheet, with the numbers where a sheet puts them and 991 in the margin."""
    import asyncio

    import pipeline_a

    monkeypatch.delenv("FACTORY_INK_FACES", raising=False)
    page = _busy_sheet(tmp_path)
    regions = [
        {"id": "r-w", "page": 1, "bbox": [430, 630, 470, 650], "text": "495 mm"},
        {"id": "r-h", "page": 1, "bbox": [225, 380, 245, 420], "text": "660 mm"},
        {"id": "r-in", "page": 1, "bbox": [430, 385, 470, 398], "text": "60 mm"},
        {"id": "r-tbl", "page": 1, "bbox": [1000, 700, 1060, 730], "text": "991 mm"},
    ]
    res = asyncio.run(pipeline_a.run_pipeline_a(
        page, ocr_text="PLATE 495 mm 660 mm 991 mm 60 mm", payload={"regions": regions, "metadata": {}},
        vision_images=[page],
    ))
    ir = res.validation.ir
    assert ir is not None, res.validation.errors
    plate = next(e for e in ir.entities if e.kind == "rect")
    assert (plate.width, plate.height) == (495.0, 660.0)
    assert vpdf.read_outline_sidecar(page)["source"] == "ink_faces"


# ── the part is the HEAVY line, not the biggest empty box ────────────────────

def _page_with_a_block_and_a_part(tmp_path, *, part_stroke=6, block_stroke=3):
    """A dimension block that is LARGER than the part, drawn in a lighter line.

    This is normaldrawing_1 in miniature: the block the dimension rows enclose took
    0.0419 of the page against the plate's 0.0381 and won on area, so the outline came
    back 2774 x 610 px for a plate that is 2762 x 1339.
    """
    page = np.full((900, 1400), 255, dtype=np.uint8)
    cv2.rectangle(page, (350, 60), (1050, 460), 0, block_stroke)   # 700x400, thin
    cv2.rectangle(page, (380, 520), (980, 870), 0, part_stroke)    # 600x350, thick
    out = tmp_path / "weights.png"
    cv2.imwrite(str(out), page)
    return out


def test_the_heavier_boundary_is_the_part_even_when_it_is_smaller(tmp_path):
    face, notes = ink_faces.part_face(_page_with_a_block_and_a_part(tmp_path), dpi=200)
    assert face is not None, notes
    x0, y0, x1, y1 = face.px_bbox
    assert 500 < y0, f"picked the block above the part: {face.px_bbox} {notes}"
    assert abs((x1 - x0) - 600) <= 20 and abs((y1 - y0) - 350) <= 20, face.px_bbox
    assert any(n.startswith("face_weights_px=") for n in notes), notes
    assert "weight_dropped=1" in notes, notes


def test_faces_drawn_at_the_same_weight_are_still_decided_by_area(tmp_path):
    """The rule leads with weight and only falls back to area for a tie — so a sheet
    whose candidates are drawn alike behaves exactly as it did before."""
    page = np.full((900, 1400), 255, dtype=np.uint8)
    cv2.rectangle(page, (350, 60), (1050, 460), 0, 5)     # 700x400
    cv2.rectangle(page, (380, 520), (980, 870), 0, 5)     # 600x350, smaller
    out = tmp_path / "same.png"
    cv2.imwrite(str(out), page)
    face, notes = ink_faces.part_face(out, dpi=200)
    assert face is not None, notes
    x0, y0, x1, y1 = face.px_bbox
    assert abs((x1 - x0) - 700) <= 20 and abs((y1 - y0) - 400) <= 20, (face.px_bbox, notes)
    assert "weight_dropped=1" not in notes, notes


def test_a_single_candidate_is_never_weighed(tmp_path):
    """One face in the band is the part whatever its weight — measuring it could only
    reject the only answer there is."""
    page = np.full((900, 1400), 255, dtype=np.uint8)
    cv2.rectangle(page, (350, 200), (1050, 700), 0, 3)
    out = tmp_path / "one.png"
    cv2.imwrite(str(out), page)
    face, notes = ink_faces.part_face(out, dpi=200)
    assert face is not None, notes
    assert not any(n.startswith("face_weights_px=") for n in notes), notes
