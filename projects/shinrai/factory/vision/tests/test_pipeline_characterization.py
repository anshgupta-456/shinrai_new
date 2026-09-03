"""End-to-end characterization of run_factory_fugu_pipeline's two head branches.

CADIMPROVEMENTPLAN §10 asks for one linear post-vision spine. The head —
merge_sketch_ir → CV boost → hole-pattern salvage → plate guards — is written twice,
once in the degraded-VLM branch and once in the main branch, and the file's own comment
records what that already cost:

    "Degraded VLM still needs OCR/CV topology repair — previously this
     early-return skipped Dimension Assignment and left origin holes."

Before this file, the ~960-line function had NO end-to-end coverage at all: every
existing test covered a helper. Extracting the head against that would be how the next
such comment gets written.

So these are characterization tests, not specification tests. They assert what the
pipeline does TODAY, captured before any extraction, with everything external faked
(ingest, the VLM, warm probes, reverify) and everything internal real — the same
merge, the same live OpenCV, the same verify. Their value is entirely in being written
first: if the refactor changes an output, that is a finding, not a test to update.
"""
from __future__ import annotations

import asyncio
import copy
import sys
from pathlib import Path

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import factory_pipeline as fp
from factory_kernel.ir import parse_sketch_ir

_OCR = "PLATE SPHC 3.2t  120 x 80  4-\u03c67  P.C.D 80"
_PAYLOAD = {
    "chunks": [{"content": _OCR, "page_start": 1, "page_end": 1}],
    "regions": [],
    "metadata": {"ocr_text": _OCR},
}
_VLM_IR = {
    "units": "mm",
    "view": "front",
    "entities": [{"id": "plate", "kind": "rect", "width": 120, "height": 80}],
    "ops": [],
    "features": [{"id": "h1", "kind": "hole", "diameter": 7, "center": [20, 20]}],
    "dimensions": [],
    "clarify": [],
    "metadata": {},
}


FLANGE_OCR = "FLANGE SS400  φ100  6-φ9  P.C.D 80  t=10"
FLANGE_IR = {
    "units": "mm",
    "view": "front",
    "entities": [{"id": "disk", "kind": "circle", "diameter": 100, "center": [0, 0]}],
    "ops": [],
    "features": [{"id": "h1", "kind": "hole", "diameter": 9, "center": [40, 0]}],
    "dimensions": [],
    "clarify": [],
    "metadata": {},
}


def _run(monkeypatch, tmp_path: Path, *, vision_ok: bool, ocr=None, vlm_ir=None):
    """Drive the real function with only its OUTSIDE faked."""

    text = ocr if ocr is not None else _OCR
    payload = {
        "chunks": [{"content": text, "page_start": 1, "page_end": 1}],
        "regions": [],
        "metadata": {"ocr_text": text},
    }

    async def fake_ingest(*a, **k):
        return copy.deepcopy(payload)

    async def fake_extract(*a, **k):
        parsed = parse_sketch_ir(copy.deepcopy(vlm_ir if vlm_ir is not None else _VLM_IR))
        if vision_ok:
            return parsed
        return fp.ValidationResult(ok=False, errors=["vision_low_confidence"], ir=parsed.ir)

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
        fp.run_factory_fugu_pipeline(
            img, tenant_id="t", product="factory", vision_images=[img]
        )
    )


def _shape(res):
    """The observable result, reduced to what a refactor must not move."""
    assert res.ir is not None, f"pipeline returned no IR: {res.errors}"
    d = res.ir.model_dump()
    meta = d.get("metadata") or {}
    verify = meta.get("verify_report") or {}
    return {
        "entities": sorted((e.get("id"), e.get("kind")) for e in d.get("entities") or []),
        "ops": [(o.get("kind"), o.get("height") or o.get("angle")) for o in d.get("ops") or []],
        "features": sorted((f.get("kind"), f.get("diameter")) for f in d.get("features") or []),
        "clarify": sorted(c.get("code") for c in d.get("clarify") or []),
        "verify_ok": verify.get("ok"),
        "verify_issues": sorted(
            i.get("code") for i in (verify.get("issues") or []) if isinstance(i, dict)
        ),
        "provenance": sorted(
            k for k in meta if k.startswith(("cv_", "ocr_bolt", "vision_deg"))
        ),
        "has_ocr_text": bool(meta.get("ocr_text")),
    }


_CV_KEYS = [
    "cv_applied", "cv_circle_count", "cv_circles", "cv_corroborated", "cv_detect",
    "cv_geometry_available", "cv_hole_count", "cv_live", "cv_notes", "cv_outline_aspect",
    "cv_outline_circular", "cv_outline_corners", "cv_outline_found", "cv_outline_rectangular",
    "cv_raw_circle_count",
]

_COMMON = {
    "entities": [("plate", "rect")],
    # The plate extrude is SYNTHESISED from the OCR sheet gauge — the VLM sent no ops.
    "ops": [("extrude", 3.2)],
    "features": [("hole", 7.0)],
    "verify_ok": False,
    "verify_issues": ["feature_count_underfit"],
    "has_ocr_text": True,
}


def test_main_branch_head_is_unchanged(monkeypatch, tmp_path):
    """Golden captured 2026-08-31, before the §10 head extraction."""
    got = _shape(_run(monkeypatch, tmp_path, vision_ok=True))
    assert got == {**_COMMON, "clarify": ["complex_drawing"], "provenance": _CV_KEYS}


def test_degraded_branch_head_is_unchanged(monkeypatch, tmp_path):
    """Same golden, plus the two things that make the degraded branch different: the
    `vision_degraded` marker, and the verify failure raised into clarify."""
    got = _shape(_run(monkeypatch, tmp_path, vision_ok=False))
    assert got == {
        **_COMMON,
        "clarify": ["complex_drawing", "feature_count_underfit"],
        "provenance": [*_CV_KEYS, "vision_degraded"],
    }


def test_both_branches_run_the_same_head_work(monkeypatch, tmp_path):
    """The property §10 is actually about: whichever way vision went, the head did the
    same work. Stated as its own test so a future divergence names itself, rather than
    showing up as two goldens that quietly drifted apart."""
    main = _shape(_run(monkeypatch, tmp_path, vision_ok=True))
    degraded = _shape(_run(monkeypatch, tmp_path, vision_ok=False))
    for key in ("entities", "ops", "features", "verify_issues", "has_ocr_text"):
        assert main[key] == degraded[key], f"head diverged on {key}"
    assert set(_CV_KEYS) <= set(degraded["provenance"]), "degraded branch skipped CV"


def test_the_pcd_bolt_salvage_still_places_every_bolt(monkeypatch, tmp_path):
    """The path the original bug actually lived in.

    The first version of this file did not reach it: its fixture had no circle entity
    and no bolt pattern, so deleting the salvage entirely left all three tests green.
    A net that cannot see the thing it was written to protect is not a net. This drawing
    is a 6-bolt flange whose VLM reading found ONE hole — exactly the underfit the
    salvage exists for, and exactly the "left origin holes" the file's comment names.
    """
    res = _run(monkeypatch, tmp_path, vision_ok=True, ocr=FLANGE_OCR, vlm_ir=FLANGE_IR)
    assert res.ir is not None, res.errors
    d = res.ir.model_dump()
    holes = [f for f in (d.get("features") or []) if f.get("kind") == "hole"]
    assert len(holes) == 6, f"OCR says 6-φ9 on a P.C.D; got {len(holes)}"
    meta = d.get("metadata") or {}
    assert meta.get("ocr_bolt_repair") is True
    assert meta.get("ocr_bolt_count") == 6


def test_the_bolt_salvage_runs_on_the_degraded_branch_too(monkeypatch, tmp_path):
    """The whole point of §10: the degraded branch must not be a step short."""
    res = _run(monkeypatch, tmp_path, vision_ok=False, ocr=FLANGE_OCR, vlm_ir=FLANGE_IR)
    assert res.ir is not None, res.errors
    d = res.ir.model_dump()
    holes = [f for f in (d.get("features") or []) if f.get("kind") == "hole"]
    assert len(holes) == 6, "a degraded VLM reading must still get its bolts placed"
    assert (d.get("metadata") or {}).get("ocr_bolt_repair") is True
