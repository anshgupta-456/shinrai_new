"""Best-of-N on the extraction seam: the silhouette picks, never worse than the first.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The mask comes from the outline sidecar (no OpenCV needed), so these run wherever the
kernel does.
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

pytest.importorskip("numpy")  # factory_pipeline imports factory_rag → numpy

import factory_pipeline as fp  # noqa: E402
import vector_pdf as vpdf  # noqa: E402
from factory_kernel.ir import ValidationResult, parse_sketch_ir  # noqa: E402

_OCR = "PLATE SS400 495 x 660 t6"


def _plate(w, h):
    return {
        "units": "mm", "view": "front",
        "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": w, "height": h}],
        "dimensions": [], "features": [], "clarify": [], "metadata": {},
        "ops": [{"kind": "extrude", "profile": "plate", "height": 6}],
    }


def _page_with_mask(tmp_path: Path) -> Path:
    """An unreadable raster plus the exact outline of a 495 x 660 part beside it."""
    png = tmp_path / "page-1.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
    poly = [(0.25, 0.23), (0.76, 0.23), (0.76, 0.70), (0.25, 0.70)]
    assert vpdf.write_outline_sidecar(png, poly, (0.25, 0.23, 0.76, 0.70), (595.0, 842.0))
    return png


def _sampler(*irs):
    calls: list[int] = []

    async def sample(seed_offset: int) -> ValidationResult:
        calls.append(seed_offset)
        return parse_sketch_ir(copy.deepcopy(irs[seed_offset - 1]))

    sample.calls = calls  # type: ignore[attr-defined]
    return sample


def test_a_better_proposal_wins_by_silhouette(tmp_path):
    page = _page_with_mask(tmp_path)
    first = parse_sketch_ir(_plate(660, 495))          # transposed: wrong silhouette
    sampler = _sampler(_plate(495, 660))               # proposal 1: the right one
    out = asyncio.run(fp.sample_best_of_n(first, sampler, n=2, cv_page=page, ocr_text=_OCR))
    plate = out.ir.entities[0]
    assert (plate.width, plate.height) == (495.0, 660.0)
    meta = out.ir.metadata["best_of_n"]
    assert meta["n"] == 2 and meta["chosen"] == 1 and "matches the drawing better" in meta["reason"]
    assert meta["ious"][1] > meta["ious"][0]
    assert sampler.calls == [1]


def test_ties_and_worse_proposals_keep_the_first(tmp_path):
    page = _page_with_mask(tmp_path)
    first = parse_sketch_ir(_plate(495, 660))
    sampler = _sampler(_plate(660, 495), _plate(495, 660))   # worse, then identical
    out = asyncio.run(fp.sample_best_of_n(first, sampler, n=3, cv_page=page, ocr_text=_OCR))
    assert out.ir.metadata["best_of_n"]["chosen"] == 0
    assert (out.ir.entities[0].width, out.ir.entities[0].height) == (495.0, 660.0)
    assert sampler.calls == [1, 2]


def test_no_mask_means_no_sampling(tmp_path):
    png = tmp_path / "bare.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
    first = parse_sketch_ir(_plate(660, 495))
    sampler = _sampler(_plate(495, 660))
    out = asyncio.run(fp.sample_best_of_n(first, sampler, n=2, cv_page=png, ocr_text=_OCR))
    assert out is first and sampler.calls == []


def test_n_of_one_and_a_failing_sampler_are_harmless(tmp_path):
    page = _page_with_mask(tmp_path)
    first = parse_sketch_ir(_plate(660, 495))

    async def boom(seed_offset: int):
        raise RuntimeError("vlm down")

    assert asyncio.run(fp.sample_best_of_n(first, boom, n=1, cv_page=page, ocr_text=_OCR)) is first
    out = asyncio.run(fp.sample_best_of_n(first, boom, n=3, cv_page=page, ocr_text=_OCR))
    assert out.ir.metadata["best_of_n"]["n"] == 1 and out.ir.metadata["best_of_n"]["chosen"] == 0


def test_the_pipeline_samples_with_distinct_seed_offsets(monkeypatch, tmp_path):
    """Through the real pipeline: N=3 → the extractor is called three times, offsets 0,1,2,
    and the winner's metadata says so."""
    monkeypatch.setenv("FACTORY_BEST_OF_N", "3")
    monkeypatch.delenv("FACTORY_EUD", raising=False)
    page = _page_with_mask(tmp_path)
    payload = {"chunks": [{"content": _OCR, "page_start": 1, "page_end": 1}], "regions": [],
               "metadata": {"ocr_text": _OCR}}
    offsets: list[int] = []
    proposals = {0: _plate(660, 495), 1: _plate(495, 660), 2: _plate(660, 495)}

    async def fake_ingest(*a, **k):
        return copy.deepcopy(payload)

    async def fake_extract(image_path, *a, seed_offset=0, **k):
        offsets.append(seed_offset)
        return parse_sketch_ir(copy.deepcopy(proposals[seed_offset]))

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
    res = asyncio.run(fp.run_factory_fugu_pipeline(page, tenant_id="t", product="factory", vision_images=[page]))
    assert res.ir is not None, res.errors
    assert offsets == [0, 1, 2]
    d = res.ir.model_dump()
    plate = next(e for e in d["entities"] if e["kind"] == "rect")
    assert {plate["width"], plate["height"]} == {495.0, 660.0}
    assert (d.get("metadata") or {}).get("best_of_n", {}).get("chosen") == 1
