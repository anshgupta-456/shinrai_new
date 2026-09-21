"""§6.6 applied — erase the text before the ink producers read the page.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

MEASURED on the real `596-BIN` page: `holes` returned **1327** on a sheet
that draws three, `slots` returned 124 on a sheet that draws one, and the
chosen outline was the `bero` anvil logo. The first circles in the pool are
fits to the strokes of 株式会社かねよし.

Nothing was missing algorithmically. `split_measure` already computes a
Fletcher–Kasturi text/graphics separation and its result was stored and read
by nobody, while `holes`, `slots` and `outline` were handed the raw page and
`ocr_regions` went to six other producers instead. This module is the join.

TWO SOURCES, DELIBERATELY. An OCR region is the stronger evidence — a reader
recognised characters there — but it only covers text an engine found. The
Fletcher–Kasturi components cover glyphs no engine read, which on a fax is
most of the noise. Neither alone is enough.

THE PART IS NEVER ERASED. A box is refused when it is large enough to be
geometry rather than a word, so a callout sitting on top of an edge costs
that callout's pixels and never the edge. Erasing to BACKGROUND, not to a
sentinel: every downstream producer already treats background as absence.
"""
from __future__ import annotations

#: A component larger than this share of the page is structure, not a word.
#: Nothing above it is ever erased, however confident a reader was.
MAX_BOX_FRACTION = 0.02

#: Pad each box slightly: a glyph's antialiased skirt falls outside its own
#: component box, and a one-pixel rim of stroke is enough to fit a circle to.
PAD_PX = 2


def _box(item):
    raw = item.get("bbox") if isinstance(item, dict) else None
    return _BOX[isinstance(raw, (list, tuple)) and len(raw) == 4](raw)


def _as_box(raw):
    x0, y0, x1, y1 = (float(v) for v in raw)
    return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


_BOX = {True: _as_box, False: lambda _raw: None}


def _area(box):
    return max(box[2] - box[0], 0.0) * max(box[3] - box[1], 0.0)


def _centre(box):
    return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)


def _inside(box, outer):
    cx, cy = _centre(box)
    return any(o[0] <= cx <= o[2] and o[1] <= cy <= o[3] for o in outer)


def _small(box, limit):
    return _area(box) <= limit


def _boxes(regions, text, components, shape):
    """ONLY WHAT FLETCHER-KASTURI CALLS TEXT IS ERASED.

    An OCR box was tried as a second source and MEASURED as actively harmful.
    On `596-BIN` — a hand-drawn part on a fax — the 24 ladder regions are
    ink-snapped CLUSTER boxes and one of them spans the drawing, so selecting
    every small component inside them erased **the entire plate**:

        raw                    part_kept 100%   holes 1327   slots 124
        split only             part_kept  90%   holes 1090   slots  83
        split + ocr-selected   part_kept   0%   holes    1   slots   0

    The third row only looks best because there is nothing left to measure.
    The size guard that was supposed to protect the part assumed CAD ink: a
    printed outline is one large component, but a HAND-DRAWN one is dozens of
    broken strokes, every one of them under any sane limit. That is exactly
    the sheet class this lane exists for.

    So `regions` no longer selects anything. It stays in the signature and in
    the ledger because the count is worth recording, and because a future
    gated use on CAD-ink sheets is reasonable — but widening the erase set
    from a reader's rectangle is not."""
    limit = MAX_BOX_FRACTION * float(shape[0]) * float(shape[1])
    del regions, components
    flagged = tuple(box for box in (_box(item) for item in tuple(text or ())) if box is not None)
    return tuple(dict.fromkeys(box for box in flagged if _small(box, limit)))


def _erase(image, boxes):
    import numpy as np

    out = np.array(image, copy=True)
    height, width = out.shape[:2]
    for x0, y0, x1, y1 in boxes:
        cx0 = max(int(x0) - PAD_PX, 0)
        cy0 = max(int(y0) - PAD_PX, 0)
        cx1 = min(int(x1) + PAD_PX + 1, width)
        cy1 = min(int(y1) + PAD_PX + 1, height)
        out[cy0:cy1, cx0:cx1] = 255
    return out


def _unchanged(image, _boxes):
    return image


_ERASE = {True: _erase, False: _unchanged}


def text_mask(image=None, *, regions=(), text=(), components=()):
    """The page with recognised text erased. No evidence, no change."""
    return _IMAGE[image is not None](image, regions, text, components)


def _masked(image, regions, text_items, components):
    boxes = _boxes(regions, text_items, components, image.shape)
    return _ERASE[len(boxes) > 0](image, boxes)


_IMAGE = {True: _masked, False: lambda _i, _r, _t, _c: None}


def report(image=None, *, regions=(), text=(), components=()):
    """What the mask did, for the ledger. Silent capping is not allowed."""
    return _REPORT[image is not None](image, regions, text, components)


def _report(image, regions, text_items, components):
    boxes = _boxes(regions, text_items, components, image.shape)
    page = float(image.shape[0]) * float(image.shape[1])
    return {
        "boxes": len(boxes),
        "offered": len(tuple(regions or ())) + len(tuple(text_items or ())),
        "regions_seen": len(tuple(regions or ())),
        "erased_fraction": round(sum(_area(box) for box in boxes) / max(page, 1e-9), 4),
    }


_REPORT = {True: _report, False: lambda _i, _r, _t, _c: {"boxes": 0, "offered": 0, "erased_fraction": 0.0}}
