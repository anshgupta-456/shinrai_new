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
