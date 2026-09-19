"""Stage 3 MEASURE → Stage 4 page dicts. Never a part crop.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`from_measure` copies an already-run `page.measure` pool. `wire` runs
that function once per page, then assembles. Relabel is not this module.
"""
from __future__ import annotations

import re

from drawing_pipeline.evidence.builder import assemble


GAUGE = re.compile(r"(?:^|[^\d.])t\s*=?\s*(\d+(?:\.\d+)?)", re.I)
PHI = re.compile(r"[φΦ⌀Øø]|穴")
PLAIN = re.compile(r"(\d+(?:\.\d+)?)")


def _bbox(outline):
    given = outline.get("bbox")
    pts = tuple(outline.get("points") or ())
    xs = tuple(float(p[0]) for p in pts)
    ys = tuple(float(p[1]) for p in pts)
    return {True: lambda: (min(xs), min(ys), max(xs), max(ys)), False: lambda: given}[len(xs) > 0]()


def _text(item):
    return str(item.get("normalized_text") or item.get("text") or item.get("original_text") or "")


def _plain_sizes(ocr):
    return tuple(
        float(PLAIN.search(text).group(1))
        for item in ocr
        for text in (_text(item),)
        if PLAIN.search(text) and not GAUGE.search(text) and not PHI.search(text)
    )


def _gauge(ocr):
    found = tuple(float(hit.group(1)) for item in ocr for hit in (GAUGE.search(_text(item)),) if hit)
    return {True: lambda: {"thickness_mm": found[0]}, False: lambda: {}}[len(found) > 0]()


def _assign(bbox, sizes):
    ranked = tuple(sorted(sizes, reverse=True))
    wide = float(bbox[2]) - float(bbox[0]) >= float(bbox[3]) - float(bbox[1])
    return {
        True: lambda: {
            "width_mm": ranked[0] if wide else ranked[1],
            "height_mm": ranked[1] if wide else ranked[0],
        },
        False: lambda: {},
    }[len(ranked) >= 2]()


def _sized(outline, ocr):
    bbox = outline.get("bbox") or _bbox(outline)
    extra = {True: lambda: _assign(bbox, _plain_sizes(ocr)), False: lambda: {}}[bbox is not None and len(bbox) == 4]()
    return {**outline, "bbox": bbox, **extra, **_gauge(ocr)}


def _outline_seed(measured):
    outline = measured.get("outline")
    return {
        True: lambda: ({**outline, "id": outline.get("id") or "outline_1", "bbox": _bbox(outline)},),
        False: lambda: (),
    }[isinstance(outline, dict)]()


def _adapt(page):
    measured = dict(page.get("measure") or {})
    listed = tuple(measured.get("outlines") or ())
    outlines = {True: listed, False: _outline_seed(measured)}[len(listed) > 0]
    ocr = page.get("ocr") or page.get("ocr_regions") or ()
    return {
        "page_id": page.get("page_id"),
        "ocr": ocr,
        "geometry": {**measured, "outlines": tuple(_sized(item, ocr) for item in outlines)},
        "drawing_no": page.get("drawing_no"),
        "footer": page.get("footer"),
        "page_role": page.get("page_role"),
        "page_size": page.get("page_size") or measured.get("page_size"),
        "title_block": page.get("title_block") or measured.get("title_block"),
        "sheet_style": page.get("sheet_style"),
        "rotation": page.get("rotation"),
        "dpi": page.get("dpi"),
        "revision": page.get("revision") or measured.get("revision"),
        "native_dpi_x": page.get("native_dpi_x") or measured.get("native_dpi_x"),
        "native_dpi_y": page.get("native_dpi_y") or measured.get("native_dpi_y"),
    }


def from_measure(document_id, pages=(), measure=None, **_discarded):
    del measure
    return assemble(document_id, pages=tuple(_adapt(page) for page in pages))


def _run_measure(page, page_measure):
    existing = page.get("measure")
    return {
        True: lambda: existing,
        False: lambda: page_measure(
            gray=page.get("gray"),
            binary=page.get("binary") if page.get("binary") is not None else page.get("gray"),
            rgb=page.get("rgb"),
            ocr_regions=page.get("ocr") or page.get("ocr_regions") or (),
            segments=page.get("segments") or (),
            spans=page.get("spans") or (),
            leaders=page.get("leaders") or (),
            frames=page.get("frames") or (),
            dpi=page.get("dpi") or 200.0,
        ),
    }[existing is not None]()


def wire(document_id, pages=(), **_discarded):
    from drawing_pipeline.geometry.page import measure as page_measure

    adapted = tuple({**page, "measure": _run_measure(page, page_measure)} for page in pages)
    return from_measure(document_id, adapted)


def document(document_id, pages=(), assignment=None, **kw):
    pkg = wire(document_id, pages, **kw)
    from drawing_pipeline.ir.parts import assign, relabel

    finish = {True: lambda: relabel(pkg, assignment), False: lambda: assign(pkg)}
    return finish[assignment is not None]()
