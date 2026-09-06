"""A selected part is cropped, and every lane reads the crop — through the real pipeline.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import asyncio
import copy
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

import factory_pipeline as fp  # noqa: E402
import part_crops as pc  # noqa: E402
from factory_kernel.ir import parse_sketch_ir  # noqa: E402
from factory_kernel.part_catalog import extract_part_catalog  # noqa: E402

THICK, THIN = 4, 1
W, H = 1600, 800
OCR = "① プレート 300 mm 400 mm t6\n② ブラケット 120 mm 400 mm t6\n材質 SS400"


def _two_part_sheet(tmp_path: Path) -> Path:
    page = np.full((H, W), 255, dtype=np.uint8)
    cv2.rectangle(page, (200, 200), (500, 600), 0, THICK)       # part ①: 300 x 400
    cv2.rectangle(page, (1000, 200), (1120, 600), 0, THICK)     # part ②: 120 x 400
    for x0, x1 in ((200, 500), (1000, 1120)):                    # a width dimension under each
        cv2.line(page, (x0, 610), (x0, 660), 0, THIN)
        cv2.line(page, (x1, 610), (x1, 660), 0, THIN)
        cv2.line(page, (x0, 640), (x1, 640), 0, THIN)
    out = tmp_path / "page-1.png"
    cv2.imwrite(str(out), page)
    return out


def _regions():
    return [
        {"id": "m1", "page": 1, "bbox": [200, 150, 260, 175], "text": "① プレート"},
        {"id": "m2", "page": 1, "bbox": [1000, 150, 1080, 175], "text": "② ブラケット"},
        {"id": "w1", "page": 1, "bbox": [330, 618, 370, 632], "text": "300 mm"},
        {"id": "w2", "page": 1, "bbox": [1040, 618, 1080, 632], "text": "120 mm"},
        {"id": "mat", "page": 1, "bbox": [1400, 740, 1500, 760], "text": "SS400"},
    ]


def test_parts_are_located_from_their_markers_and_ink(tmp_path):
    page = _two_part_sheet(tmp_path)
    catalog = extract_part_catalog(OCR)
    located, notes = pc.locate_catalog_on_page(catalog, page, _regions(), units_per_px=1.0)
    assert "parts_located=2" in notes, notes
    a = next(p for p in located if p["id"] == "part-01")
    b = next(p for p in located if p["id"] == "part-02")
    ax0, _ay0, ax1, _ay1 = a["bbox"]
    bx0, _by0, bx1, _by1 = b["bbox"]
    assert ax0 * W < 200 and ax1 * W > 500 and ax1 * W < 900, "part ① spans its own ink, not ②'s"
    assert bx0 * W > 900 and bx0 * W < 1000 and bx1 * W > 1120


def test_crop_and_region_shift(tmp_path):
    page = _two_part_sheet(tmp_path)
    cropped = pc.crop_part(page, (0.6, 0.15, 0.75, 0.85), part_id="part-02")
    assert cropped is not None
    crop, origin, size = cropped
    assert crop.is_file() and origin == (960, 120) and size[0] > 200
    shifted = pc.shift_regions(_regions(), origin, size, units_per_px=1.0)
    ids = {r["id"] for r in shifted}
    assert ids == {"m2", "w2"}, "only the regions inside the crop, in the crop's frame"
    w2 = next(r for r in shifted if r["id"] == "w2")
    assert w2["bbox"] == [80.0, 498.0, 120.0, 512.0]


def test_points_shift_in_points():
    regions = [{"id": "r", "page": 1, "bbox": [72.0, 36.0, 108.0, 54.0], "text": "x"}]  # points
    shifted = pc.shift_regions(regions, (100, 50), (400, 300), units_per_px=72 / 200)  # 100 px = 36 pt
    assert [round(v, 2) for v in shifted[0]["bbox"]] == [36.0, 18.0, 72.0, 36.0]


def _run(monkeypatch, page: Path, *, selected: str | None):
    payload = {"chunks": [{"content": OCR, "page_start": 1, "page_end": 1}], "regions": _regions(),
               "metadata": {"ocr_text": OCR}}
    seen: dict = {}

    async def fake_ingest(*a, **k):
        return copy.deepcopy(payload)

    async def fake_extract(image_path, *a, **k):
        seen["extract"] = list(image_path) if isinstance(image_path, list) else [image_path]
        return parse_sketch_ir({
            "units": "mm", "view": "front",
            "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": 120, "height": 400}],
            "dimensions": [], "features": [],
            "ops": [{"kind": "extrude", "profile": "plate", "height": 6}], "clarify": [], "metadata": {},
        })

    async def fake_reverify(vision_input, ir_dict, **k):
        return ir_dict

    async def warm(*a, **k):
        return True

    monkeypatch.setattr(fp, "ingest_sketch", fake_ingest)
    monkeypatch.setattr(fp, "extract_sketch_ir", fake_extract)
    monkeypatch.setattr(fp, "extract_sketch_ir_via_eud", fake_extract)
    monkeypatch.setattr(fp, "_run_reverify_pass", fake_reverify)
    monkeypatch.setattr(fp, "should_run_pipeline_a", lambda: False)
    for name in ("ensure_qwen9b_warm", "ensure_gemma12b_warm", "ensure_gemma_warm"):
        if hasattr(fp, name):
            monkeypatch.setattr(fp, name, warm)
    res = asyncio.run(fp.run_factory_fugu_pipeline(
        page, tenant_id="t", product="factory", vision_images=[page], selected_part_id=selected,
    ))
    seen["result"] = res
    return seen


def test_without_a_selection_the_largest_part_is_read_and_named(monkeypatch, tmp_path):
    """No selection used to return NO geometry, which asked the operator to choose between
    parts they had not been shown. Since 2026-09-07 the sheet is read as its LARGEST
    located part and the clarify says which, so a model always exists to look at.

    Largest, not first: on complex_drawing_2 marker order put a 100 mm bracket ahead of
    the 500 x 480 panel the sheet is actually about."""
    page = _two_part_sheet(tmp_path)
    seen = _run(monkeypatch, page, selected=None)
    res = seen["result"]
    assert res.ir is not None, res.errors
    parts = {p.id: p for p in res.ir.parts}
    assert set(parts) == {"part-01", "part-02"}
    assert parts["part-01"].bbox is not None and parts["part-02"].bbox is not None
    assert "extract" in seen, "a sheet with no selection is still READ, not refused"
    areas = {
        pid: (pt.bbox[2] - pt.bbox[0]) * (pt.bbox[3] - pt.bbox[1])
        for pid, pt in parts.items()
    }
    assert res.ir.selected_part_id == max(areas, key=areas.__getitem__)
    codes = {c.code for c in (res.clarify or [])}
    assert "multi_part_autoselected" in codes, "the operator must be told nobody chose"


def test_a_selected_part_is_read_from_its_crop(monkeypatch, tmp_path):
    page = _two_part_sheet(tmp_path)
    seen = _run(monkeypatch, page, selected="part-02")
    res = seen["result"]
    assert res.ir is not None, res.errors
    images = seen["extract"]
    assert len(images) == 1 and pc.CROP_MARK in Path(images[0]).name, images
    assert Path(images[0]).is_file()
    from PIL import Image

    with Image.open(images[0]) as im:
        w, _h = im.size
    assert w < W // 2, "the crop is part ②'s region, not the sheet"
