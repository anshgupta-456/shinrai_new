"""`verify_report.reprojection` is no longer null — end to end, through the real head.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

STL-RESCORE-2026-09-04 found `reprojection: null` on all five re-scored jobs: the check
existed, was tested, and was wired to nothing. This drives the real
``run_factory_fugu_pipeline`` — only its outside faked, exactly as the characterization
harness does — against a real synthesised sheet, and asserts the report is there.

The second test is the calibration contract at the pipeline level: a solid that does not
match the ink produces the ADVISORY code in the verify report and NOT a clarify, so an
uncalibrated threshold cannot turn a job into NO-CAD by default.
"""
from __future__ import annotations

import asyncio
import copy
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

import factory_pipeline as fp  # noqa: E402
from factory_kernel.ir import parse_sketch_ir  # noqa: E402

_OCR = "PLATE SS400  495 x 660  t6"


def _sheet(tmp_path: Path, part_w: int, part_h: int) -> Path:
    page = np.full((1200, 1600), 255, dtype=np.uint8)
    cv2.rectangle(page, (20, 20), (1579, 1179), 0, 3)
    x0, y0 = 800 - part_w // 2, 600 - part_h // 2
    cv2.rectangle(page, (x0, y0), (x0 + part_w, y0 + part_h), 0, 4)
    out = tmp_path / "drawing.png"
    cv2.imwrite(str(out), page)
    return out


def _vlm_ir(w: float, h: float, *, with_dims: bool = True) -> dict:
    """What the vision lane hands the pipeline. The real lane emits `w`/`h` dimensions
    bound to the plate, stamped `vlm` by `_normalize_vision_ir`; `with_dims=False` is
    the dimension-less shape an older job or a bare OCR fallback carries."""
    dims = (
        [
            {"type": "linear", "id": "w", "value": w, "target": "plate.w", "source": "vlm"},
            {"type": "linear", "id": "h", "value": h, "target": "plate.h", "source": "vlm"},
        ]
        if with_dims
        else []
    )
    return {
        "units": "mm",
        "view": "front",
        "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": w, "height": h}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 6.0}],
        "features": [],
        "dimensions": dims,
        "clarify": [],
        "metadata": {},
    }


def _run(monkeypatch, img: Path, vlm_ir: dict):
    payload = {
        "chunks": [{"content": _OCR, "page_start": 1, "page_end": 1}],
        "regions": [],
        "metadata": {"ocr_text": _OCR},
    }

    async def fake_ingest(*a, **k):
        return copy.deepcopy(payload)

    async def fake_extract(*a, **k):
        return parse_sketch_ir(copy.deepcopy(vlm_ir))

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
    monkeypatch.delenv("FACTORY_REPROJECTION_GATE", raising=False)
    return asyncio.run(
        fp.run_factory_fugu_pipeline(img, tenant_id="t", product="factory", vision_images=[img])
    )


def _report(res) -> dict:
    assert res.ir is not None, f"pipeline returned no IR: {res.errors}"
    meta = res.ir.model_dump().get("metadata") or {}
    report = meta.get("verify_report")
    assert isinstance(report, dict), "verify_report must be on the IR"
    return report


def test_the_reprojection_report_is_finally_not_null(monkeypatch, tmp_path: Path) -> None:
    img = _sheet(tmp_path, 495, 660)
    report = _report(_run(monkeypatch, img, _vlm_ir(495, 660)))
    rp = report.get("reprojection")
    assert rp is not None, "the §6 check ran and was recorded"
    assert rp["available"] is True
    assert [v["view"] for v in rp["views"]] == ["front"]
    assert rp["ok"] is True and rp["min_iou"] >= 0.9


def test_a_mismatch_is_advisory_by_default_and_never_a_clarify(monkeypatch, tmp_path: Path) -> None:
    """The measured shape: the ink says 495 x 660, the solid says 991 x 911."""
    img = _sheet(tmp_path, 495, 660)
    res = _run(monkeypatch, img, _vlm_ir(991, 911))
    report = _report(res)
    rp = report.get("reprojection")
    assert rp is not None and rp["ok"] is False and rp["min_iou"] < 0.85
    codes = {i.get("code") for i in report.get("issues") or []}
    assert "reprojection_mismatch_advisory" in codes
    assert "reprojection_mismatch" not in codes
    clarify_codes = {c.code for c in (res.ir.clarify or [])}
    assert not (clarify_codes & {"reprojection_mismatch", "reprojection_mismatch_advisory"})


def test_an_unreadable_page_leaves_the_report_null_not_failed(monkeypatch, tmp_path: Path) -> None:
    """The characterization harness's stub PNG: cv2 cannot decode it, so the honest
    answer is 'not checked' — the goldens that run on it must not move."""
    stub = tmp_path / "drawing.png"
    stub.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
    report = _report(_run(monkeypatch, stub, _vlm_ir(120, 80)))
    assert report.get("reprojection") is None
    assert not any(str(i.get("code", "")).startswith("reprojection") for i in report.get("issues") or [])


def test_merge_transposes_a_dimensionless_plate_and_reprojection_catches_it(
    monkeypatch, tmp_path: Path
) -> None:
    """A defect this check found on its first end-to-end run, pinned so it stays visible.

    `merge.py` synthesises the plate span from "the two largest distinct linears" and
    assigns width = the LARGER one — an assumption that parts are wider than tall — then
    overwrites the entity in place. On a 495 x 660 drawing whose vision IR carries no
    dimensions, the correct 495 x 660 entity becomes 660 x 495: same area, same two
    numbers, and every numeric gate passes it. The silhouette does not — the CV outline
    aspect is 0.75 and the solid's is 1.33. This is what `reprojection: null` was hiding.

    The fix belongs in merge (orient the pair to the drawn aspect, do not overwrite a
    vision entity) and is a separate change; until then this test is the record.
    """
    img = _sheet(tmp_path, 495, 660)
    res = _run(monkeypatch, img, _vlm_ir(495, 660, with_dims=False))
    d = res.ir.model_dump()
    plate = d["entities"][0]
    assert (plate["width"], plate["height"]) == (660.0, 495.0), "merge transposed the plate"
    report = _report(res)
    rp = report["reprojection"]
    assert rp is not None and rp["ok"] is False
    assert rp["min_iou"] < 0.85
    assert "reprojection_mismatch_advisory" in {i.get("code") for i in report.get("issues") or []}
