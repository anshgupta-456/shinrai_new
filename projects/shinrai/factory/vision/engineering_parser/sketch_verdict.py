"""Was the GEOMETRY printed or drawn by hand? — the dispatch verdict Phase 2 owes.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. Two reasons, and the second is the urgent one.

``CAD-ARCHITECTURE-PLAN-2026-09-05.md`` §6: *"Hand faxes are not to scale; the ink lane's
mm/px and the silhouette check must degrade to advisory on them. ``dispatch`` needs a
'sketch' verdict — from the absence of a title block and straightness statistics."* A
recovered scale of 3.7 mm/px is meaningless on a freehand sketch, and a silhouette IoU
against a hand-drawn outline is not evidence of anything.

And: ``ink_faces`` is DOCUMENTED to decline hand sketches — *"Hand sketches drawn at one
weight leave no thick ink, or an outline that is not watertight, and both come back
None"*. So its coverage figure over a mixed corpus adds correct refusals to real failures
and reports the sum as failure. Measured 2026-09-05: a face on 21 of 69 files, quoted as
"30 % coverage", against a denominator nobody had checked. This is the denominator.

WHAT IT MEASURES — angle CONCENTRATION, not straightness.

Printed geometry is laid out on exactly two perpendicular axes: nearly all of its line
mass sits within a degree of the dominant axis, and widening the tolerance to five degrees
adds almost nothing. A hand fills that 1-5 degree band even when it is using a ruler. So
the statistic is the SPREAD between the two tolerances, measured around the dominant axis
found on the page — which makes it invariant to scan skew, and invariant to how large the
part is drawn.

TWO STATISTICS THAT DO NOT WORK, both measured on labelled pages the same day. Do not
reach for them again:

* **The fraction of ink in long axis-aligned runs.** A hand-ruled line IS axis-aligned; at
  one degree of tilt it stays in the same pixel row for ~57 px, so short runs pass. Raising
  the minimum run length then measures how BIG the part is drawn — a printed drawing of a
  small part scored 0.000 while a hand-drawn sheet of a large one scored 0.206.
* **The absolute angle.** A scanned page is skewed, so zero degrees is not where the axis
  is. Concentration around the observed axis is the invariant; its position is not.

HONEST BOUNDS. The thresholds come from **nine** hand-labelled pages, so they are a
starting point, not a calibration: printed scored 0.000-0.032, one sheet of printed
geometry under handwritten annotation scored 0.085, and freehand scored 0.245-0.451. The
band between them is reported as ``mixed`` rather than forced to a side, because that is
where the genuinely mixed sheet landed. It reads geometry, not intent: a printed drawing
covered in handwritten notes is ``printed``, which is the right answer for the ink lane.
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


#: At or below this spread the geometry was plotted. Labelled printed pages: 0.000-0.032.
PRINTED_MAX = _frac("FACTORY_SKETCH_PRINTED_MAX", 0.05)
#: At or above this it was drawn by hand. Labelled freehand pages: 0.245-0.451.
SKETCH_MIN = _frac("FACTORY_SKETCH_SKETCH_MIN", 0.15)
#: The page's render resolution when the caller does not say.
DEFAULT_DPI = _frac("FACTORY_SKETCH_RENDER_DPI", 200.0)
#: A segment shorter than this carries no reliable angle — glyph strokes are not geometry.
MIN_SEG_MM = _frac("FACTORY_SKETCH_MIN_SEG_MM", 8.0)
#: Below this many segments the page has no geometry to judge, and the verdict abstains.
MIN_SEGMENTS = int(_frac("FACTORY_SKETCH_MIN_SEGMENTS", 8))


def sketch_verdict_enabled() -> bool:
    from factory_kernel.switches import switch_on

    return switch_on("FACTORY_SKETCH_VERDICT", default=True)


@dataclass(frozen=True)
class SketchVerdict:
    #: ``printed`` · ``sketch`` · ``mixed`` · ``unknown``
    verdict: str
    #: ``within_5deg - within_1deg`` — the discriminator.
    spread: float
    within_1deg: float
    within_5deg: float
    segments: int
    #: The dominant axis in degrees on [0, 90). Page skew, effectively.
    dominant_deg: float
    notes: list[str] = field(default_factory=list)

    @property
    def is_sketch(self) -> bool:
        return self.verdict == "sketch"

    @property
    def scale_is_meaningful(self) -> bool:
        """Whether a recovered mm/px may be trusted. A sketch is not to scale, and a
        ``mixed`` page has not earned the benefit of the doubt."""
        return self.verdict == "printed"

    def as_record(self) -> dict:
        return {
            "verdict": self.verdict,
            "spread": round(self.spread, 4),
            "within_1deg": round(self.within_1deg, 4),
            "within_5deg": round(self.within_5deg, 4),
            "segments": self.segments,
            "dominant_deg": round(self.dominant_deg, 2),
            "notes": list(self.notes),
        }


def _unknown(*notes: str) -> SketchVerdict:
    return SketchVerdict("unknown", 0.0, 0.0, 0.0, 0, 0.0, list(notes))


def angle_spread(gray: "np.ndarray", *, dpi: float | None = None) -> SketchVerdict:
    """The verdict for one already-loaded page. Never raises."""
    if cv2 is None or np is None:
        return _unknown(f"cv_unavailable:{CV_IMPORT_ERROR}")
    try:
        d = float(dpi) if dpi and dpi > 0 else DEFAULT_DPI
        _thresh, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        min_len = max(20, int(round(MIN_SEG_MM * d / 25.4)))
        segs = cv2.HoughLinesP(
            ink, 1, np.pi / 720.0, threshold=50, minLineLength=min_len, maxLineGap=3
        )
        if segs is None or len(segs) < MIN_SEGMENTS:
            return _unknown(f"too_few_segments={0 if segs is None else len(segs)}")
        # HoughLinesP returns (N, 1, 4) on OpenCV 4 and (N, 4) on OpenCV 5. Reshaping
        # rather than indexing [:, 0, :] reads both: under cv2 5.0 the indexed form
        # raised IndexError, which this module's fail-soft `except` turned into a bare
        # `unknown` verdict — a silent downgrade rather than a visible break.
        segs = np.asarray(segs).reshape(-1, 4)
        dx = segs[:, 2] - segs[:, 0]
        dy = segs[:, 3] - segs[:, 1]
        lengths = np.hypot(dx, dy)
        total = float(lengths.sum())
        if total <= 0:
            return _unknown("degenerate_segments")
        # mod 90: the two perpendicular axes of a drawing are one family, so a vertical
        # edge and a horizontal one vote for the same axis rather than against it.
        ang = np.degrees(np.arctan2(dy, dx)) % 90.0
        hist, edges = np.histogram(ang, bins=180, range=(0, 90), weights=lengths)
        top = int(hist.argmax())
        dominant = float((edges[top] + edges[top + 1]) / 2.0)
        off = np.abs(ang - dominant)
        off = np.minimum(off, 90.0 - off)  # wrap at the family boundary
        within_1 = float(lengths[off <= 1.0].sum() / total)
        within_5 = float(lengths[off <= 5.0].sum() / total)
        spread = max(0.0, within_5 - within_1)
        if spread <= PRINTED_MAX:
            verdict = "printed"
        elif spread >= SKETCH_MIN:
            verdict = "sketch"
        else:
            verdict = "mixed"
        return SketchVerdict(
            verdict=verdict,
            spread=spread,
            within_1deg=within_1,
            within_5deg=within_5,
            segments=int(len(segs)),
            dominant_deg=dominant,
            notes=[f"min_seg_px={min_len}"],
        )
    except Exception as exc:  # noqa: BLE001 — additive; a verdict never breaks a job
        return _unknown(f"error:{type(exc).__name__}")


def page_verdict(image_path: Path | None, *, dpi: float | None = None) -> SketchVerdict:
    """The verdict for a rendered page. ``unknown`` rather than an exception, always."""
    if cv2 is None or np is None:
        return _unknown(f"cv_unavailable:{CV_IMPORT_ERROR}")
    if image_path is None or not Path(image_path).is_file():
        return _unknown("no_image")
    img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return _unknown("unreadable_image")
    if img.shape[0] < 16 or img.shape[1] < 16:
        return _unknown("image_too_small")
    return angle_spread(img, dpi=dpi)
