"""The feature cap sits on the extraction seam of the real pipeline.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Drives ``run_factory_fugu_pipeline`` with only its outside faked (the characterization
harness's shape) and the measured runaway as the VLM's answer: a 495 x 660 plate read
correctly, then 152 holes marching off the sheet. Before the cap this job died NO-CAD on
``holes_off_plate``; now the plate survives with the sheet's five holes and a hard
clarify that says what happened.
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

pytest.importorskip("numpy")  # factory_pipeline → factory_rag imports it at module level

import factory_pipeline as fp  # noqa: E402
from factory_kernel.ir import ValidationResult, parse_sketch_ir  # noqa: E402

_OCR = "BASE PLATE  SS400  495 x 660  t6  5-φ9"


def _runaway_ir():
    holes = []
    n = 0
    for r in range(38):
        for c in range(4):
            n += 1
            holes.append({"kind": "hole", "id": f"h{n}", "center": [60.0 + c * 120.0, 20.0 * (r + 1)], "diameter": 9.0})
    return {
        "units": "mm", "view": "front",
        "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": 495, "height": 660}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 495, "target": "plate.w"},
            {"type": "linear", "id": "h", "value": 660, "target": "plate.h"},
        ],
        "features": holes,
        "ops": [{"kind": "extrude", "profile": "plate", "height": 6}],
        "clarify": [],
        "metadata": {},
    }


def _run(monkeypatch, tmp_path: Path, vlm_ir: dict):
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

    img = tmp_path / "drawing.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
    return asyncio.run(
        fp.run_factory_fugu_pipeline(img, tenant_id="t", product="factory", vision_images=[img])
    )


def test_the_runaway_is_capped_before_merge_and_the_plate_survives(monkeypatch, tmp_path):
    res = _run(monkeypatch, tmp_path, _runaway_ir())
    assert res.ir is not None, res.errors
    d = res.ir.model_dump()
    plate = next(e for e in d["entities"] if e["kind"] == "rect")
    # Compared as a set: merge still assigns the larger of the two largest linears to
    # WIDTH and transposes a taller-than-wide plate (pinned in test_pipeline_reprojection,
    # the fix is a separate change). What matters here is that the plate the model read
    # is the plate that came out — not 72 x 54, not NO-CAD.
    assert {plate["width"], plate["height"]} == {495.0, 660.0}
    holes = [f for f in d["features"] if f["kind"] == "hole"]
    assert len(holes) == 5, f"the sheet says 5-φ9; got {len(holes)}"
    assert all(0 <= h["center"][1] <= 660 for h in holes)
    codes = {c["code"] for c in d.get("clarify") or []}
    assert "hole_count_overrun" in codes
    assert "holes_off_plate" not in codes, "the runaway tail must not reach verify"
    cap = (d.get("metadata") or {}).get("feature_cap") or {}
    assert cap.get("applied") is True
    assert cap.get("holes_before") == 152 and cap.get("holes_after") == 5
    assert cap.get("expected_holes") == 5


def test_a_sane_reading_passes_through_untouched(monkeypatch, tmp_path):
    ir = _runaway_ir()
    ir["features"] = ir["features"][:5]
    res = _run(monkeypatch, tmp_path, ir)
    assert res.ir is not None, res.errors
    d = res.ir.model_dump()
    assert "feature_cap" not in (d.get("metadata") or {})
    assert "hole_count_overrun" not in {c["code"] for c in d.get("clarify") or []}


def test_cap_vision_result_keeps_the_original_when_nothing_applies():
    parsed = parse_sketch_ir(_runaway_ir() | {"features": []})
    assert fp.cap_vision_result(parsed, ocr_text=_OCR) is parsed
    assert fp.cap_vision_result(ValidationResult(ok=False, errors=["x"]), ocr_text=_OCR).ir is None
