"""Per-view crops reach the EXTRACTOR and nothing else — through the real pipeline.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Only the outside is faked (ingest, the VLM, warm probes, reverify); the crop builder,
the segmenter and the head are real. The extractor must receive the page and then the
crops; reverify must still receive the page alone; and with the flag off nothing about
the image list changes.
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
import view_crops as vc  # noqa: E402
from factory_kernel.ir import parse_sketch_ir  # noqa: E402

_OCR = "PLATE SS400  400 x 400  t6  1-φ7"
_IR = {
    "units": "mm", "view": "front",
    "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": 400, "height": 400}],
    "dimensions": [], "features": [{"kind": "hole", "id": "h1", "center": [80, 80], "diameter": 7}],
    "ops": [{"kind": "extrude", "profile": "plate", "height": 6}], "clarify": [], "metadata": {},
}


def _sheet(tmp_path: Path) -> Path:
    page = np.full((800, 1200), 255, dtype=np.uint8)
    cv2.rectangle(page, (100, 200), (500, 600), 0, 3)
    cv2.rectangle(page, (800, 250), (950, 550), 0, 3)
    out = tmp_path / "page-1.png"
    cv2.imwrite(str(out), page)
    return out


def _run(monkeypatch, img: Path) -> dict:
    payload = {"chunks": [{"content": _OCR, "page_start": 1, "page_end": 1}], "regions": [],
               "metadata": {"ocr_text": _OCR}}
    seen: dict = {}

    async def fake_ingest(*a, **k):
        return copy.deepcopy(payload)

    async def fake_extract(image_path, *a, **k):
        seen["extract"] = list(image_path) if isinstance(image_path, list) else [image_path]
        return parse_sketch_ir(copy.deepcopy(_IR))

    async def fake_reverify(vision_input, ir_dict, **k):
        seen["reverify"] = list(vision_input) if isinstance(vision_input, list) else [vision_input]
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
    res = asyncio.run(
        fp.run_factory_fugu_pipeline(img, tenant_id="t", product="factory", vision_images=[img])
    )
    assert res.ir is not None, res.errors
    seen["result"] = res
    return seen


def test_with_the_flag_on_the_extractor_sees_page_then_crops(monkeypatch, tmp_path):
    monkeypatch.setenv("FACTORY_VIEW_CROPS", "1")
    img = _sheet(tmp_path)
    seen = _run(monkeypatch, img)
    images = seen["extract"]
    assert images[0] == img, "the page comes first"
    assert len(images) == 3, images
    assert all(vc.is_view_crop(p) for p in images[1:])
    assert all(Path(p).is_file() for p in images[1:])
    assert Path(images[1]).parent == tmp_path / "view-crops", "no job dir → beside the page"
    assert seen["reverify"] == [img], "reverify keeps reading the pages alone"


def test_with_the_flag_off_nothing_changes(monkeypatch, tmp_path):
    monkeypatch.delenv("FACTORY_VIEW_CROPS", raising=False)
    img = _sheet(tmp_path)
    seen = _run(monkeypatch, img)
    assert seen["extract"] == [img]
    assert not (tmp_path / "view-crops").exists()
