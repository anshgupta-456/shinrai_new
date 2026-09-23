"""Spec 10b — one frozen job per §4A document class."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from drawing_pipeline.pipeline import call
from drawing_pipeline.runtime.fingerprint import PIPELINE_VERSION

GOLDENS = Path(__file__).resolve().parent / "goldens"


def _blank(h=160, w=220):
    return np.full((h, w), 255, dtype=np.uint8)


def _circle_page():
    import cv2

    page = _blank()
    cv2.circle(page, (100, 100), 18, 0, 2)
    return page


def _phi12():
    return ({"id": "ocr_001", "text": "φ12", "normalized_text": "φ12", "bbox": (40.0, 8.0, 72.0, 26.0)},)


def _snapshot(job, klass):
    report = job.get("verify_report") or {}
    ir_body = job.get("ir") or {}
    dims = tuple(ir_body.get("dimensions") or ())
    return {
        "class": klass,
        "pipeline_version": PIPELINE_VERSION,
        "parts": len(tuple((job.get("package") or {}).get("parts") or ())),
        "cam_primitives": list(item.get("primitive") for item in (job.get("cam_records") or ())),
        "verify_status": report.get("status"),
        "verify_checks": list(item.get("name") for item in (report.get("checks") or ())),
        "driving_false": list(item.get("id") for item in dims if item.get("driving") is False),
    }


def _run(document_id, pages, **extra):
    return call("pipeline.run", document_id, pages=pages, **extra)


def _load(name):
    return json.loads((GOLDENS / name).read_text(encoding="utf-8"))


def test_golden_cad_ink_job_is_stable():
    """CHANGED 2026-09-22 (P6, the cap): four circles became one, and one is
    the truth — this page draws a single 18 px ring. It reached the IR four
    times because hough, ransac and the ellipse lane each measured it
    (18.44, 18.70, 16.96) and a fourth fit was as wide as the outline.

    This golden is also what caught the cap's own bug: `dropped_duplicates`
    came back 0 because `holes.measure` returns the centre as a NUMPY
    ARRAY and the first `_centre` accepted only list/tuple, so both the
    duplicate and containment rules were inert on every real page while
    their unit tests, which pass tuples, stayed green."""
    page = _circle_page()
    out = _run(
        "golden_cad_ink",
        ({"gray": page, "binary": page, "ocr": _phi12(), "spans": (((100.0, 80.0), (56.0, 26.0)),), "dpi": 200.0},),
    )
    assert _snapshot(out, "cad_ink") == _load("cad_ink.json")


def test_golden_hand_drawn_job_is_stable():
    page = _blank()
    page[40:42, 40:160] = 0
    page[118:120, 40:160] = 0
    page[40:120, 40:42] = 0
    page[40:120, 158:160] = 0
    ocr = ({"id": "ocr_qty", "text": "×4", "normalized_text": "×4", "bbox": (70.0, 8.0, 100.0, 24.0)},)
    out = _run("golden_hand_drawn", ({"gray": page, "binary": page, "ocr": ocr, "dpi": 200.0},))
    assert _snapshot(out, "hand_drawn") == _load("hand_drawn.json")


def test_golden_bundle_job_is_stable():
    page = _circle_page()
    pages = (
        {
            "gray": page,
            "binary": page,
            "ocr": ({"id": "ocr_f1", "text": "1/2", "normalized_text": "1/2", "bbox": (10.0, 140.0, 40.0, 155.0)},),
            "dpi": 200.0,
        },
        {
            "gray": page,
            "binary": page,
            "ocr": ({"id": "ocr_f2", "text": "2/2", "normalized_text": "2/2", "bbox": (10.0, 140.0, 40.0, 155.0)},),
            "dpi": 200.0,
        },
    )
    out = _run("golden_bundle", pages)
    assert _snapshot(out, "bundle") == _load("bundle.json")


def test_golden_multi_part_job_is_stable():
    page = _blank(h=160, w=320)
    page[20:100, 20:140] = 0
    page[20:22, 22:138] = 255
    page[98:100, 22:138] = 255
    page[22:98, 20:22] = 255
    page[22:98, 138:140] = 255
    page[20:100, 180:300] = 0
    page[20:22, 182:298] = 255
    page[98:100, 182:298] = 255
    page[22:98, 180:182] = 255
    page[22:98, 298:300] = 255
    ocr = (
        {"id": "ocr_a", "text": "①", "normalized_text": "①", "bbox": (24.0, 4.0, 44.0, 22.0)},
        {"id": "ocr_b", "text": "②", "normalized_text": "②", "bbox": (184.0, 4.0, 204.0, 22.0)},
    )
    out = _run("golden_multi_part", ({"gray": page, "binary": page, "ocr": ocr, "dpi": 200.0},))
    assert _snapshot(out, "multi_part") == _load("multi_part.json")


def test_golden_annotated_job_is_stable():
    """CHANGED 2026-09-22 (P6, the cap): two circles became one. This page
    draws a SOLID SQUARE and no circle at all, so the honest number is
    zero — the cap halved the noise, it did not remove it. Recorded rather
    than rounded up: one spurious circle survives on a page with none."""
    import cv2

    rgb = np.full((80, 100, 3), 255, dtype=np.uint8)
    rgb[10:30, 10:30] = (30, 30, 220)
    gray = cv2.cvtColor(rgb, cv2.COLOR_BGR2GRAY)
    out = _run(
        "golden_annotated",
        ({"gray": gray, "binary": gray, "rgb": rgb, "ocr": _phi12(), "dpi": 200.0},),
    )
    assert _snapshot(out, "annotated") == _load("annotated.json")
