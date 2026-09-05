"""The hole SYMBOL — a small ring with a centre cross — matched as the stereotype it is.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. Two lanes already look for holes and neither sees these. Measured on
``complex_drawing_1`` (2026-09-05), a faint one-weight fax of a 495 x 660 plate:

* **Hough** (``circles.detect_circles``) returns **nothing** at every accumulator from 150
  down to 105, and above that it floods — 241 circles at acc 60, covering 18x the plate.
  At acc 90 the count (37) lands inside the 35-50 the STL implies, but the diameters are
  193-902 px against a real hole of ~20 px: **not one hole-sized circle**. It is not a
  threshold that needs moving; the detector does not see the feature.
* **The enclosed-region lane** cannot see them either, because the centre-mark cross
  **quarters the ring's interior** — there is no round face to find, only four arcs.

The symbol itself is highly stereotyped, so match it directly. On a 700 x 500 crop carrying
five holes this finds **5 of 5**, with one false positive on the ``M10`` callout text — and
that false positive is the lowest-scoring, smallest-radius hit of the six.

TRUST. This owns POSITION and COUNT only. The drawn ring is a **symbol**, not a measurement:
a tapped hole is drawn at a legible size, not at Ø10, so ``radius_px`` says where the hole is
and how confident the match was — never how big the hole is. The diameter belongs to the
printed callout (``n-φD``), exactly as it does everywhere else in this pipeline.

WHAT IT IS NOT. It is not a hole *placer*: it reports pixels, and ``ink_holes.holes_from_ink``
still owns turning pixels into features at a bound scale, inside a bound frame.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

CV_IMPORT_ERROR = ""
try:
    import cv2
    import numpy as np
except ImportError as exc:  # pragma: no cover — additive; callers degrade
    cv2 = None  # type: ignore[assignment]
    np = None  # type: ignore[assignment]
    CV_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"


def _frac(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


#: Normalised-correlation score a match must reach. 0.55 gave 5/5 with one false positive
#: on callout text; 0.45 gave 34 hits on the same crop, which is mostly text.
MATCH_MIN = _frac("FACTORY_HOLE_SYMBOL_MIN_SCORE", 0.55)
#: Symbol radii to try, in mm on the page. A drawn hole mark is legible-sized, not
#: to-scale: 0.75-2.0 mm covers what the corpus draws at 200 dpi (6-16 px).
MIN_R_MM = _frac("FACTORY_HOLE_SYMBOL_MIN_R_MM", 0.75)
MAX_R_MM = _frac("FACTORY_HOLE_SYMBOL_MAX_R_MM", 2.0)
#: The page's render resolution when the caller does not say.
DEFAULT_DPI = _frac("FACTORY_SKETCH_RENDER_DPI", 200.0)
#: Two matches closer than this fraction of the larger radius are one symbol.
NMS_FRAC = _frac("FACTORY_HOLE_SYMBOL_NMS", 0.9)
#: Stop after this many, best-scoring first — a page of text cannot flood the caller.
MAX_SYMBOLS = int(_frac("FACTORY_HOLE_SYMBOL_MAX", 200))


def hole_symbols_enabled() -> bool:
    from factory_kernel.switches import switch_on

    return switch_on("FACTORY_HOLE_SYMBOLS", default=False)


@dataclass(frozen=True)
class HoleSymbol:
    """Where a hole mark is, and how well it matched. NOT how big the hole is."""

    center_norm: tuple[float, float]      # page-normalised, top-left
    center_px: tuple[float, float]
    #: The DRAWN ring's radius. A symbol size, not the hole's — the callout owns diameter.
    radius_px: float
    score: float


@dataclass
class HoleSymbolResult:
    symbols: list[HoleSymbol] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    #: False when OpenCV is missing, so "none found" and "cannot look" stay distinct.
    available: bool = False


def hole_mark_template(radius_px: int, *, cross: bool = True, stroke: int = 2):
    """A ring of ``radius_px``, with the centre-mark cross that makes it a hole mark."""
    size = 2 * radius_px + 2 * stroke + 5
    t = np.zeros((size, size), np.float32)
    c = size // 2
    cv2.circle(t, (c, c), radius_px, 1.0, stroke)
    if cross:
        arm = int(radius_px * 1.45)
        cv2.line(t, (c - arm, c), (c + arm, c), 1.0, stroke)
        cv2.line(t, (c, c - arm), (c, c + arm), 1.0, stroke)
    return t


def match_hole_symbols(
    image_path: Path | None,
    *,
    dpi: float | None = None,
    min_score: float | None = None,
    cross: bool = True,
) -> HoleSymbolResult:
    """Every hole mark on the page, best-scoring first. Never raises."""
    out = HoleSymbolResult()
    if cv2 is None or np is None:
        out.notes.append(f"cv_unavailable:{CV_IMPORT_ERROR}")
        return out
    if image_path is None or not Path(image_path).is_file():
        out.notes.append("no_image")
        return out
    try:
        img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
        if img is None:
            out.notes.append("unreadable_image")
            return out
        out.available = True
        height, width = img.shape[:2]
        d = float(dpi) if dpi and dpi > 0 else DEFAULT_DPI
        thresh = MATCH_MIN if min_score is None else float(min_score)
        lo = max(3, int(round(MIN_R_MM * d / 25.4)))
        hi = max(lo + 1, int(round(MAX_R_MM * d / 25.4)))
        out.notes.append(f"radii_px={lo}..{hi}")

        _t, ink = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        src = (ink > 0).astype(np.float32)

        hits: list[tuple[float, float, int, float]] = []
        for r in range(lo, hi + 1):
            tmpl = hole_mark_template(r, cross=cross)
            if tmpl.shape[0] >= src.shape[0] or tmpl.shape[1] >= src.shape[1]:
                continue
            res = cv2.matchTemplate(src, tmpl, cv2.TM_CCOEFF_NORMED)
            ys, xs = np.where(res >= thresh)
            off = tmpl.shape[0] // 2
            for y, x in zip(ys, xs):
                hits.append((float(x + off), float(y + off), r, float(res[y, x])))
        out.notes.append(f"raw_hits={len(hits)}")

        # best score wins a neighbourhood; a ring matched at two radii is one hole
        hits.sort(key=lambda h: -h[3])
        kept: list[tuple[float, float, int, float]] = []
        for cx, cy, r, s in hits:
            keep = True
            for kx, ky, kr, _ks in kept:
                if (cx - kx) ** 2 + (cy - ky) ** 2 <= (NMS_FRAC * max(r, kr)) ** 2:
                    keep = False
                    break
            if keep:
                kept.append((cx, cy, r, s))
            if len(kept) >= MAX_SYMBOLS:
                out.notes.append(f"capped={MAX_SYMBOLS}")
                break

        out.symbols = [
            HoleSymbol(
                center_norm=(cx / width, cy / height),
                center_px=(cx, cy),
                radius_px=float(r),
                score=s,
            )
            for cx, cy, r, s in kept
        ]
        out.notes.append(f"symbols={len(out.symbols)}")
        return out
    except Exception as exc:  # noqa: BLE001 — additive; a proposal never breaks a job
        out.notes.append(f"error:{type(exc).__name__}")
        return out
