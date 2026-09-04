"""Pipeline A binds the plate to the numbers beside the outline — on a real page.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A synthetic sheet with one rectangle, OCR regions in page pixels (an image upload),
and the 2026-09-04 trap: 991 in a table where "the two largest linears" would find it.
"""
from __future__ import annotations

import asyncio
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

import pipeline_a  # noqa: E402

_OCR = "PLATE SS400 t6 495 mm 660 mm 991 mm 60 mm"


def _sheet(tmp_path: Path) -> Path:
    page = np.full((800, 1200), 255, dtype=np.uint8)
    cv2.rectangle(page, (300, 200), (700, 600), 0, 3)   # the part
    out = tmp_path / "page-1.png"
    cv2.imwrite(str(out), page)
    return out


def _regions() -> list[dict]:
    # Pixel bboxes (an image upload is OCR'd as-is): width above the outline, height to
    # its left, a feature dimension inside, and the trap in a table bottom-right.
    return [
        {"id": "r-w", "page": 1, "bbox": [470, 150, 530, 180], "text": "495 mm"},
        {"id": "r-h", "page": 1, "bbox": [230, 380, 260, 420], "text": "660 mm"},
        {"id": "r-in", "page": 1, "bbox": [480, 380, 520, 400], "text": "60 mm"},
        {"id": "r-tbl", "page": 1, "bbox": [1000, 700, 1060, 730], "text": "991 mm"},
    ]


def _run(img: Path, ocr: str, regions: list[dict]):
    return asyncio.run(
        pipeline_a.run_pipeline_a(
            img, ocr_text=ocr, payload={"regions": regions, "metadata": {}}, vision_images=[img],
        )
    )


def test_pipeline_a_reads_the_extent_from_the_bands(monkeypatch, tmp_path):
    monkeypatch.delenv("FACTORY_EXTENT_BINDING", raising=False)
    res = _run(_sheet(tmp_path), _OCR, _regions())
    ir = res.validation.ir
    assert ir is not None, res.validation.errors
    plate = next(e for e in ir.entities if e.kind == "rect")
    assert (plate.width, plate.height) == (495.0, 660.0), "991 sat in a table, not in a band"
    srcs = {d.id: getattr(d, "source", None) for d in ir.dimensions if d.id in ("d_w", "d_h")}
    assert srcs == {"d_w": "ocr_positioned", "d_h": "ocr_positioned"}
    binding = (ir.metadata or {}).get("extent_binding") or {}
    assert binding.get("width", {}).get("region_id") == "r-w"
    assert binding.get("height", {}).get("side") == "left"


def test_with_the_flag_off_the_old_guess_stands(monkeypatch, tmp_path):
    monkeypatch.setenv("FACTORY_EXTENT_BINDING", "0")
    res = _run(_sheet(tmp_path), _OCR, _regions())
    ir = res.validation.ir
    assert ir is not None
    plate = next(e for e in ir.entities if e.kind == "rect")
    assert (plate.width, plate.height) == (991.0, 660.0)
    assert "extent_binding" not in (ir.metadata or {})
