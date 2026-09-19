"""Whole-page OCR intake before the expensive treatment ladder.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The original read has two jobs: seed the region boxes and identify pages that
must not become geometry. Drawing pages continue through the complete ladder;
CAM-dialog pages retain searchable OCR but stop before refinement and measure.
"""
from __future__ import annotations

from drawing_pipeline.evidence.builder import page_role
from drawing_pipeline.ocr.normalize import normalize

NO_GEOMETRY = frozenset({"cam_screenshot"})
SOURCES = ("paddle", "paddle_en", "uocr")


def read(page, job, *, call, refine):
    return _MODE[job.get("readers") is not None](page, job, call, refine)


def _injected(page, job, _call, refine):
    return refine(page, job)


def _live(page, job, call, refine):
    raw = call(
        "live.original",
        page,
        image=page.get("rgb") if page.get("rgb") is not None else page.get("gray"),
        paddle_url=job.get("paddle_url") or "",
        uocr_url=job.get("uocr_url") or "",
    )
    seeded = attach(page, raw)
    return _FINISH[seeded.get("page_role") in NO_GEOMETRY](seeded, job, refine)


def attach(page, raw):
    ocr = tuple(
        _ocr_row(source, index, row)
        for source in SOURCES
        for index, row in enumerate(raw.get(source) or (), 1)
    )
    return {
        **page,
        **{source: tuple(raw.get(source) or ()) for source in SOURCES},
        "ocr": ocr,
        "ocr_calls": tuple(raw.get("calls") or ()),
        "page_role": page.get("page_role") or page_role(ocr=ocr),
    }


def _ocr_row(source, index, row):
    text = str(row.get("text") or "")
    folded = normalize(text)
    box = tuple(float(value) for value in (row.get("bbox") or ()))
    return {
        "id": f"ocr_{source}_{index:03d}",
        "text": text,
        "original_text": text,
        "normalized_text": folded["normalized_text"],
        "language": folded.get("language"),
        "bbox": box,
        "engine": source,
        "consensus": False,
        "agreement": 0.0,
        "iterations": 1,
    }


def _keep(seeded, _job, _refine):
    return seeded


def _refine(seeded, job, refine):
    # The quick rows identify the page; the full ladder replaces them on a
    # drawing while retaining their boxes as region proposals.
    return refine({key: value for key, value in seeded.items() if key != "ocr"}, job)


_MODE = {True: _injected, False: _live}
_FINISH = {True: _keep, False: _refine}
