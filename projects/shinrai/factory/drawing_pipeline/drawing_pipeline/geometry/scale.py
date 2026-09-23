"""§6.4 — px_per_mm from printed scale and from dimension spans. Never guessed.

THE INK ADJUDICATES THE TEXT. A dimension in mm is `measured span length` over
`the number an engine read beside it`, so neither lane decides alone: OCR owns
the scalar, deterministic geometry owns the length. That is the trust boundary
made arithmetic -- a model may propose a number, never be the source of one.

WHICH IS ALSO HOW A WRONG READING IS CAUGHT. Every span yields its own
`px_per_mm`. Ten that agree and one that does not are not eleven opinions; the
one is a misread number, and it is reconciled by MEDIAN so it loses the vote
rather than moving the answer. `residual_pct` keeps the spread visible.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A driving-dimension bind onto a feature is Stage 4. This module fills
`px_per_mm` from `尺度`/`SCALE 1:N` and from a span whose nearby OCR text
is a number. No token, no span: `px_per_mm` is None.
"""
from __future__ import annotations

import re

import numpy as np

PRINTED = re.compile(r"(?:尺度|SCALE)\s*1\s*[:：]\s*(\d+(?:\.\d+)?)", re.I)
DIM = re.compile(r"(?:[φΦ⌀Øø]|R)?\s*(\d+(?:\.\d+)?)")


def _none(_match=None, _dpi=None):
    return {"px_per_mm": None, "source": None}


def _printed(match, dpi):
    n = float(match.group(1))
    return {
        "px_per_mm": (dpi / 25.4) / n,
        "source": "printed_scale",
        "confidence": 0.5,
        "evidence": (),
    }


_FROM = {True: _printed, False: _none}


def _first_match(regions):
    texts = tuple(
        region.get("normalized_text") or region.get("text") or "" for region in regions
    )
    found = tuple(filter(None, (PRINTED.search(text) for text in texts)))
    return (found + (None,))[0]


def _center_xy(box):
    return np.array(((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0))


def _center_none(_box):
    return None


_CENTER_OF = {True: _center_xy, False: _center_none}


def _center(region):
    box = region.get("bbox")
    return _CENTER_OF[box is not None and len(box) == 4](box)


def _text(region):
    return region.get("normalized_text") or region.get("text") or ""


def _one_span(span, regions):
    p0, p1 = (np.asarray(span[0], dtype=float), np.asarray(span[1], dtype=float))
    length = float(np.linalg.norm(p1 - p0))
    mid = (p0 + p1) / 2.0
    ranked = tuple(
        sorted(
            (region for region in regions if _center(region) is not None),
            key=lambda region: float(np.linalg.norm(_center(region) - mid)),
        )
    )
    region = (ranked + (None,))[0]
    match = DIM.search(_text(region)) if region is not None else None
    value = float(match.group(1)) if match is not None else None
    return _SPAN[value is not None and value > 0](length, value, region)


def _emit_span(length, value, region):
    return {
        "px_per_mm": length / value,
        "source": "dimension_binding",
        "confidence": 0.9,
        "evidence": (region.get("id") or _text(region),),
    }


_SPAN = {True: _emit_span, False: lambda *_a: _none()}


def _mean_spans(ok):
    """The MEDIAN span, not the mean: one bad OCR number must not move the page.

    Each span contributes `length / value`, where `length` is measured ink and
    `value` is what an engine read beside it. A mean lets a single garbled read
    drag `px_per_mm` for the whole sheet -- and then EVERY dimension on it is
    wrong together, consistently, carrying `confidence: 0.9`. That is the worst
    shape a failure can take here, because it looks like agreement.

    The corpus produces exactly that input. Measured on 013-HT page 1, PaddleOCR
    returned `1332-00110011` where the truth is `〒332-0011`, and
    `2026年ろ月Ｓ目ＮО-月う日` for a date. A `DIM` match on either yields a number,
    and the mean would carry it.

    A median is majority-rules over spans: the outlier loses the vote instead of
    shifting it. No threshold and nothing is rejected -- `residual_pct` and
    `spans_agreeing` still report the spread, so a page whose spans genuinely
    disagree says so rather than hiding behind a plausible average.
    """
    values = tuple(item["px_per_mm"] for item in ok)
    median = float(np.median(values))
    residual = float(np.ptp(values) / max(median, 1e-9) * 100.0)
    first = ok[0]
    evidence = tuple(item for row in ok for item in row.get("evidence") or ())
    return {
        **first,
        "px_per_mm": median,
        "spans_agreeing": len(ok),
        "residual_pct": residual,
        "evidence": evidence,
    }


_MEAN = {True: _mean_spans, False: lambda _ok: _none()}


def _bind(spans, regions, page_shape=None, dpi=200.0):
    """A number belongs to the line it is WRITTEN ON — see `binding.py`.

    `_one_span` took the region NEAREST THE SPAN'S MIDPOINT, and on a real
    CAD sheet with 293 OCR rows that is usually some other number: MEASURED
    97.0 px/mm with a 159.7 % residual on a page whose true scale is about
    7.9. It is kept below as the fallback for a caller with no page shape,
    where a containment test cannot be expressed."""
    return _BOUND[page_shape is not None](spans, regions, page_shape, dpi)


def _on_the_line(spans, regions, page_shape, dpi):
    from drawing_pipeline.geometry.binding import bind as bind_on_the_line

    out = bind_on_the_line(spans, regions, page_shape=page_shape, dpi=dpi)
    return _WROTE[out["px_per_mm"] is not None](out)


def _as_scale(out):
    return {
        "px_per_mm": out["px_per_mm"],
        "source": "dimension_line",
        "confidence": 0.95,
        "support": out["support"],
        "outliers": out["outliers"],
        "evidence": tuple(row["region_id"] for row in out["bindings"] if row["region_id"]),
    }


_WROTE = {True: _as_scale, False: lambda _out: _none()}


def _nearest_midpoint(spans, regions, _page_shape, _dpi):
    scored = tuple(_one_span(span, regions) for span in spans)
    ok = tuple(item for item in scored if item.get("px_per_mm") is not None)
    return _MEAN[len(ok) > 0](ok)


_BOUND = {True: _on_the_line, False: _nearest_midpoint}


def _choose(filled, _fallback):
    return max(filled, key=lambda item: float(item.get("confidence") or 0.0))


_CHOOSE = {True: _choose, False: lambda _filled, fallback: fallback}


def read(ocr_regions, *, dpi=200.0, spans=(), extra=(), page_shape=None):
    """`extra` joins the same argmax pool — today the §6.4 ordinate datum,
    which is computed upstream because it also owns the datum evidence.
    A candidate that does not fit loses; nothing gates it out."""
    printed = _FROM[_first_match(ocr_regions) is not None](_first_match(ocr_regions), dpi)
    bound = _bind(spans, ocr_regions, page_shape, dpi)
    pool = (bound, printed) + tuple(extra or ())
    filled = tuple(item for item in pool if item.get("px_per_mm") is not None)
    return _CHOOSE[len(filled) > 0](filled, printed)
