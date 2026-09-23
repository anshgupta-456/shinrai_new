"""Stage 3 MEASURE → Stage 4 page dicts. Never a part crop.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`from_measure` copies an already-run `page.measure` pool. `wire` runs
that function once per page, then assembles. Relabel is not this module.
"""
from __future__ import annotations

import re

from drawing_pipeline.evidence.builder import assemble


GAUGE = re.compile(r"(?:^|[^\d.])t\s*=?\s*(\d+(?:\.\d+)?)", re.I)


def _bbox(outline):
    given = outline.get("bbox")
    pts = tuple(outline.get("points") or ())
    xs = tuple(float(p[0]) for p in pts)
    ys = tuple(float(p[1]) for p in pts)
    return {True: lambda: (min(xs), min(ys), max(xs), max(ys)), False: lambda: given}[len(xs) > 0]()


def _text(item):
    return str(item.get("normalized_text") or item.get("text") or item.get("original_text") or "")


#: The engines in the order their account of a gauge is trusted.
#:
#: A GAUGE IS NOT SUBJECT TO `_one_account`. `regions._one_account` keeps the
#: highest-priority engine that read anything and drops the rest, which is
#: right for TEXT -- joining two engines' accounts of one line gave
#: `御中 1#p cp 御中`. It is wrong for a gauge, because the gauge is a NUMBER
#: matched by pattern and cannot be duplicated into anything.
#:
#: MEASURED on `easy_drawing_1`, both pages: the material line is
#: `SUS304 No1 t8`, and `paddle_en` reads exactly that -- and `t8` on its own
#: -- so `GAUGE` matches and gives 8. PaddleOCR's own account of the same row
#: is `ヤ0230に` and `81`, which carries no gauge; paddle outranks paddle_en,
#: so the settled row had none and the plate was extruded at the 1.0 mm
#: fallback against a stated t8. Both pages shipped a solid 8x too thin.
GAUGE_SOURCES = ("paddle", "paddle_en", "uocr")


def engine_text(page):
    """Every engine's own account, for the readers that want all of them."""
    return tuple(
        {"text": str(row.get("text") or "")}
        for key in GAUGE_SOURCES
        for row in (page.get(key) or ())
    )


#: A GAUGE IS A MATERIAL THICKNESS, AND THE SHEET IS FULL OF OTHER `t`s.
#:
#: Sheet and plate run from foil to about 50 mm; nothing thicker is bent or
#: cut on this equipment, and nothing thinner is called out as a gauge.
#:
#: MEASURED on `013-260303-4586-HT` the moment the gauge began reading every
#: engine's account: it returned **3 320 011 mm**. The sheet's letterhead
#: carries `〒332-0011`, PaddleOCR renders the 〒 as a Latin T, and
#: `T3320011` is `t` followed by digits -- a postal code read as a plate
#: thickness, and a solid extruded to it. The widening was right; it needed
#: a bound, and the bound is what a gauge IS rather than a guard on one
#: string's shape.
GAUGE_MIN_MM = 0.1
GAUGE_MAX_MM = 50.0


def _plausible_gauge(value):
    return GAUGE_MIN_MM <= value <= GAUGE_MAX_MM


def _gauge(ocr):
    found = tuple(
        value
        for item in ocr
        for hit in (GAUGE.search(_text(item)),)
        if hit
        for value in (float(hit.group(1)),)
        if _plausible_gauge(value)
    )
    return {True: lambda: {"thickness_mm": found[0]}, False: lambda: {}}[len(found) > 0]()


def _measured(extent):
    """The axes a dimension LINE named — rank 5 `ink_span`.

    `geometry/binding.py` binds a number to the span it is written on and
    reports a span whose ends ARE the outline's edges as that axis. Either
    axis may be absent; half an answer is not a reason to invent the other
    half."""
    rows = {
        name: row
        for name in ("width", "height")
        for row in ((extent or {}).get(name),)
        if isinstance(row, dict) and row.get("value_mm") is not None
    }
    found = {f"{name}_mm": float(row["value_mm"]) for name, row in rows.items()}
    # The rank belongs to the row, not to this function: a span on the
    # outline's edges is `ink_span`, a number beside the edge is
    # `ocr_positioned`, and a job record that calls them the same thing
    # cannot be read back.
    sources = tuple(sorted({row.get("source") or "ink_span" for row in rows.values()}))
    return {**found, **_STAMP_EXTENT[len(found) > 0]("+".join(sources))}


def _from_pixels(bbox, px_per_mm):
    """The outline's own pixels over a resolved scale — rank 4 `cv`.

    No number is read here, so this cannot pick up a phone number; it can
    only be as wrong as the outline and the scale already are, and both are
    recorded."""
    return {
        "width_mm": round((float(bbox[2]) - float(bbox[0])) / px_per_mm, 3),
        "height_mm": round((float(bbox[3]) - float(bbox[1])) / px_per_mm, 3),
        **_STAMP_EXTENT[True]("cv"),
    }


_STAMP_EXTENT = {True: lambda source: {"extent_source": source}, False: lambda _s: {}}


def _px_ok(bbox, px_per_mm):
    return bbox is not None and len(bbox) == 4 and isinstance(px_per_mm, (int, float)) and px_per_mm > 0


def _extent(outline, bbox, extent, px_per_mm):
    """A MEASURED extent, else the pixels over a scale, else nothing.

    THE GUESS IS GONE. This took every bare number on the page, sorted them
    descending and called the largest two the two axes. On the three-row
    fixture it was written against that is right; MEASURED on
    `143-260302-5738-NGN-HX` page 1 there are 293 OCR rows and 43 of them
    parse as a bare number, so the plate's size was decided by whichever
    drawing number, date fragment or quantity happened to sort highest.
    That is the `guess` rank writing the field Stage 7 extrudes."""
    del outline
    measured = _measured(extent)
    return _EXTENT[len(measured) > 0](measured, bbox, px_per_mm)


_EXTENT = {
    True: lambda measured, _bbox, _ppm: measured,
    False: lambda _m, bbox, ppm: _PIXELS[_px_ok(bbox, ppm)](bbox, ppm),
}
_PIXELS = {True: _from_pixels, False: lambda _bbox, _ppm: {}}


def _sized(outline, ocr, extent=None, px_per_mm=None, engines=()):
    bbox = outline.get("bbox") or _bbox(outline)
    # The extent reads the SETTLED rows, which carry position. The gauge reads
    # every engine's account as well, because the engine that saw it is not
    # always the one that won the region.
    return {**outline, "bbox": bbox, **_extent(outline, bbox, extent, px_per_mm),
            **_gauge(tuple(ocr) + tuple(engines))}


def _outline_seed(measured, page_id=None):
    """The seeded outline's id is PAGE-SCOPED.

    It was the constant `outline_1`, so every page in a document produced an
    outline with the same id -- and `provenance.index` keys rows by id with
    `setdefault`, so page 1's outline shadowed every later page's. Each page's
    outline FEATURE then read page 1's width, height and thickness.

    MEASURED on `easy_drawing_1`: page 1 is an 80 x 80 plate and page 2 is
    72 x 54, and both pages' outline features carried 80.0 x 60.1. It was
    invisible while a linked dimension overwrote those params afterwards --
    the per-page dimensions happened to be right -- so the collision only
    surfaced once `_params_from` stopped letting an unprovenanced dimension
    override a measurement."""
    outline = measured.get("outline")
    fallback = "_".join(part for part in (str(page_id or ""), "outline_1") if part)
    return {
        True: lambda: ({**outline, "id": outline.get("id") or fallback, "bbox": _bbox(outline)},),
        False: lambda: (),
    }[isinstance(outline, dict)]()


def _adapt(page):
    measured = dict(page.get("measure") or {})
    listed = tuple(measured.get("outlines") or ())
    outlines = {True: listed, False: _outline_seed(measured, page.get("page_id"))}[len(listed) > 0]
    ocr = page.get("ocr") or page.get("ocr_regions") or ()
    return {
        "page_id": page.get("page_id"),
        "ocr": ocr,
        "geometry": {
            **measured,
            "outlines": tuple(
                _sized(item, ocr, measured.get("extent"),
                       (measured.get("scale") or {}).get("px_per_mm"),
                       engines=engine_text(page))
                for item in outlines
            ),
        },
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
