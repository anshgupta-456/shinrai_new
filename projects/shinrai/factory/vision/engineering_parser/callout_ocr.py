"""Per-callout crop re-reading — the second half of §3.2.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHOLE-SHEET RECOGNITION IS THE LOSS. A drawing arrives as one large page and the
detector's ``det_limit_side_len`` is a downscale CAP, so a 300 dpi A3 sheet is shrunk
to 2880 px on its long side before anything is recognised. A "Ø10" callout that was 30
px tall on the source is then ~18 px tall at the recogniser, which is where the
characteristic corruptions come from (Ø120 → "20 mm", "1 2D mm" — measured 2026-07-17,
recorded in ``imageprep.fit_for_detector``). The page is downscaled because the PAGE is
big; the callout never was.

So: read the page once to find WHERE the callouts are, then re-read each callout from
the ORIGINAL pixels, in its own tiny image that no cap will ever shrink. Combined with
the orientation sweep (``ocr-server/orientation.py``) this is the §3.2 lift — the same
engine, given the resolution and the angle it needed the first time.

WHAT THIS MODULE IS AND IS NOT. Everything here is deterministic and network-free: it
decides which regions are worth a second look, computes their crop boxes, and folds the
re-reads back in. The actual OCR call is injected by the caller (``reader``), because
a module that reaches the network is a module nobody tests, and the selection policy is
the part that decides whether the re-read helps or just costs.

TRUST. A crop re-read never invents a dimension: it re-reads pixels that are already on
the sheet, at a resolution the engine can actually resolve, and the result still goes
through the same ``parse_ocr_dimensions`` as everything else. A crop that comes back
unreadable stays unreadable — it does not fall back to the low-resolution guess, which
would be choosing the reading we already know to be the corrupt one.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from factory_kernel.merge import OcrDimension, parse_ocr_dimensions

#: A region has to look like it is TRYING to be a dimension before we spend a crop on
#: it. Deliberately loose — this is a candidate filter, not a parser; the authority on
#: whether a string IS a dimension remains ``parse_ocr_dimensions``.
_DIMENSION_HINT = re.compile(
    r"(?:[0-9]"                       # any digit at all, or …
    r"|[ØøΦφ⌀]"                       # a diameter glyph
    r"|\bR\b|\bC\b|\bM\d"             # radius / chamfer / thread callouts
    r"|[tT]\s*=)"                     # sheet gauge
)

#: Digits misread as letters are the corruption we are trying to undo, so a region of
#: pure prose is not a candidate however many characters it has. Title blocks, company
#: names and note paragraphs are all long; a dimension callout is short.
MAX_CALLOUT_CHARS = 24

#: Below this the engine is telling us it could not read the crop it found. Those are
#: exactly the ones worth re-reading — a low-confidence read is a located callout with
#: a corrupted string, which is the shape of the whole-sheet downscale failure.
LOW_CONFIDENCE = 0.80


@dataclass(frozen=True)
class CalloutCrop:
    """One region to re-read, in ORIGINAL page pixels."""

    region_id: str
    page: int
    box: tuple[int, int, int, int]  # left, top, right, bottom — PIL crop order
    text: str                        # what the whole-sheet pass thought it said
    confidence: float | None
    reason: str                      # unparsed | low_confidence


def looks_like_a_callout(text: str) -> bool:
    """Cheap candidate filter: short, and containing something dimension-shaped."""
    t = (text or "").strip()
    if not t or len(t) > MAX_CALLOUT_CHARS:
        return False
    return bool(_DIMENSION_HINT.search(t))


def crop_box(
    bbox: Iterable[float],
    *,
    page_width: int,
    page_height: int,
    pad_frac: float = 0.25,
    min_pad: int = 4,
) -> tuple[int, int, int, int] | None:
    """A padded, clamped, integer crop box — or None if the bbox is unusable.

    The padding is proportional to the box, with a floor. A recogniser handed a glyph
    flush against the crop edge reads it as a different glyph (the 8/B and 0/D families
    especially), and a fixed pixel pad is either useless on a large callout or eats the
    neighbouring dimension on a small one.

    Returns None rather than an empty or inverted box for a degenerate bbox, so a
    malformed region from any upstream lane skips the re-read instead of raising in the
    middle of a page.
    """
    try:
        x0, y0, x1, y1 = (float(v) for v in list(bbox)[:4])
    except (TypeError, ValueError):
        return None
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    if x1 - x0 <= 0 or y1 - y0 <= 0:
        return None
    pad_x = max(min_pad, (x1 - x0) * pad_frac)
    pad_y = max(min_pad, (y1 - y0) * pad_frac)
    left = max(0, int(x0 - pad_x))
    top = max(0, int(y0 - pad_y))
    right = min(page_width, int(x1 + pad_x) + 1)
    bottom = min(page_height, int(y1 + pad_y) + 1)
    if right - left < 2 or bottom - top < 2:
        return None
    return left, top, right, bottom


def select_callouts(
    regions: list[dict[str, Any]],
    *,
    page_width: int,
    page_height: int,
    max_crops: int = 40,
    low_confidence: float = LOW_CONFIDENCE,
) -> list[CalloutCrop]:
    """The regions worth a second, full-resolution look.

    Two reasons qualify, and they are recorded separately because they mean different
    things when the numbers are read back:

    * ``unparsed`` — the region looks like a callout but yielded no dimension. A
      rotated "Ø10" that came back as a bare glyph with its digits lost.
    * ``low_confidence`` — the engine found the callout and told us it was unsure.

    MEASURED WHILE BUILDING THIS, and it inverts which of the two matters. The
    characteristic downscale corruptions mostly still PARSE:

        "1 2D mm" -> linear 1.0, linear 2.0        (was Ø120)
        "20 mm"   -> linear 20.0                   (was Ø120)
        "12O"     -> linear 12.0                   (was 120)

    So the dangerous failure is not an unreadable callout — it is a confidently
    reported WRONG NUMBER that every downstream check accepts, because a number is
    exactly what it was expecting. ``unparsed`` catches the honest failures;
    ``low_confidence`` is what catches these, and it is the reason a per-region score
    is worth insisting on from the OCR lane. A lane that reports no confidence at all
    can only re-read the callouts that failed outright, which is the smaller half.

    A region that parsed cleanly at high confidence is left alone: re-reading it can
    only cost time or introduce a disagreement, and there is no failure to fix.

    ``max_crops`` bounds the work. A dense sheet has hundreds of text regions and the
    re-read is a network round trip each; the cap keeps a pathological page from
    turning a 20 s parse into a 10 min one. Candidates are sorted worst-first so the
    cap drops the least promising, never an arbitrary tail.
    """
    scored: list[tuple[float, CalloutCrop]] = []
    for idx, region in enumerate(regions or []):
        if not isinstance(region, dict):
            continue
        text = str(region.get("text") or region.get("content") or "")
        if not looks_like_a_callout(text):
            continue
        raw_conf = region.get("confidence")
        conf = float(raw_conf) if isinstance(raw_conf, (int, float)) else None
        parsed = bool(parse_ocr_dimensions(text))
        if parsed and (conf is None or conf >= low_confidence):
            continue
        box = crop_box(
            region.get("bbox") or [], page_width=page_width, page_height=page_height
        )
        if box is None:
            continue
        scored.append((
            conf if conf is not None else 0.0,
            CalloutCrop(
                region_id=str(region.get("id") or region.get("region_id") or f"r{idx}"),
                page=max(1, int(region.get("page") or region.get("page_number") or 1)),
                box=box,
                text=text,
                confidence=conf,
                reason="unparsed" if not parsed else "low_confidence",
            ),
        ))
    scored.sort(key=lambda pair: pair[0])
    return [crop for _score, crop in scored[:max_crops]]


@dataclass(frozen=True)
class CalloutRead:
    """What a crop re-read produced, kept beside where it came from."""

    crop: CalloutCrop
    text: str
    dimensions: tuple[OcrDimension, ...]


def read_callouts(
    crops: list[CalloutCrop],
    reader: Callable[[CalloutCrop], str],
) -> list[CalloutRead]:
    """Run ``reader`` over each crop, fail-soft per crop.

    One crop that errors — a timeout, a 500 from the sidecar — must not cost the page
    the other thirty-nine reads. The failure is dropped rather than recorded as an
    empty read, because "we could not ask" and "we asked and there was nothing there"
    are different facts and only the second one is evidence about the drawing.
    """
    out: list[CalloutRead] = []
    for crop in crops:
        try:
            text = reader(crop) or ""
        except Exception:  # noqa: BLE001 — one crop never costs the page
            continue
        dims = tuple(parse_ocr_dimensions(text))
        if not dims:
            continue
        out.append(CalloutRead(crop=crop, text=text, dimensions=dims))
    return out


def merge_callout_reads(
    page_dimensions: list[OcrDimension],
    reads: list[CalloutRead],
) -> tuple[list[OcrDimension], list[str]]:
    """Fold crop re-reads into the page's dimensions. Returns ``(dims, notes)``.

    A crop read is ADDITIVE. It contributes a dimension the whole-sheet pass did not
    have; it never overwrites one the whole-sheet pass did have, even though the crop
    is the higher-resolution read of the two. That restraint is deliberate: a silent
    replacement is a number changing under the operator with no record, and the two
    readings disagreeing is a fact worth surfacing rather than resolving by fiat. The
    disagreement is returned as a note so the pipeline can raise it, which is what
    invariant #3 asks for — conflicting becomes review, not a winner.
    """
    merged = list(page_dimensions)
    have = {(d.kind, round(d.value, 4)) for d in merged}
    notes: list[str] = []
    for read in reads:
        for dim in read.dimensions:
            key = (dim.kind, round(dim.value, 4))
            if key in have:
                continue
            same_kind = [d.value for d in page_dimensions if d.kind == dim.kind]
            if same_kind and read.crop.reason == "low_confidence":
                notes.append(
                    f"callout {read.crop.region_id}: whole-sheet read "
                    f"{read.crop.text!r} vs crop re-read {read.text!r}"
                )
            merged.append(dim)
            have.add(key)
    return merged, notes
