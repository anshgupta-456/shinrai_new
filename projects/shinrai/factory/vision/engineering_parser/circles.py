"""Deterministic circle/arc detection from raster CAD drawings.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The single-shot VLM UNDER-enumerates circular features on complex drawings — it
sees "a disk with a hole" and stops, missing bolt patterns (measured: 32% of
circles found on real ParaCAD drawings). A deterministic Hough pass is the
missing backstop: on clean CAD line-art it finds ~91% of circles (measured,
same corpus), with near-perfect recall. It owns COUNT and POSITION (topology,
vision's domain) — never the diameter VALUE, which stays OCR's authority.

Design rules (project invariant #4 — nothing hardcoded):
  * Every SPATIAL threshold is a FRACTION of the image's short side, so the
    detector is resolution-independent (a 960px sketch and a 3000px scan behave
    identically). No absolute pixel constant appears below.
  * The Hough sensitivity (accumulator + edge threshold) is env-configurable;
    the defaults are the measured knee of a sweep on labelled drawings, not a
    per-drawing or per-dataset tuning.
  * Concentric circles (a hole drawn with its Ø-callout ring, or a counterbore)
    are ONE feature, merged by shared centre — this is what turns raw Hough's
    2-16x over-count into a ~1x count.
  * Graceful degradation: if OpenCV is absent the detector returns an empty
    result and the pipeline falls back to the VLM (current behaviour) — so
    adding it is purely additive and never breaks an existing deploy.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

#: Empty when OpenCV imported. Otherwise WHY it did not — kept so the degradation
#: can be REPORTED (``engineering_parser.cv_backend_status``) rather than merely
#: survived. Graceful degradation that says nothing is indistinguishable from a
#: drawing with no holes in it.
CV_IMPORT_ERROR = ""

try:
    import cv2
    import numpy as np
except ImportError as exc:  # pragma: no cover — additive; pipeline falls back to the VLM
    cv2 = None  # type: ignore[assignment]
    np = None  # type: ignore[assignment]
    CV_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"


def _frac(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


# All fractions of the image SHORT side (resolution-independent), env-overridable.
MIN_RADIUS_FRAC = _frac("FACTORY_CIRCLE_MIN_R_FRAC", 0.01)    # a hole is >= ~1% of the drawing
MAX_RADIUS_FRAC = _frac("FACTORY_CIRCLE_MAX_R_FRAC", 0.45)    # a ring is <= ~45% of the drawing
MIN_DIST_FRAC = _frac("FACTORY_CIRCLE_MIN_DIST_FRAC", 0.015)  # distinct centres this far apart
CONCENTRIC_FRAC = _frac("FACTORY_CIRCLE_CONCENTRIC_FRAC", 0.03)  # centres within this = one feature
# Hough sensitivity — measured knee (acc 150 → 91% found / ±1.1 on the ParaCAD GT sweep).
# Lower it (e.g. 90) for MORE recall on simple/thin-line drawings — candidate
# verification below keeps that safe (synthetic false-circle over-detection stayed
# 0/72 at every threshold measured), at the cost of some over-count on busy drawings.
ACCUMULATOR_THRESHOLD = _frac("FACTORY_CIRCLE_ACC_THRESH", 150.0)
CANNY_HIGH = _frac("FACTORY_CIRCLE_CANNY_HI", 80.0)

# Candidate verification — every Hough candidate is kept only if a real edge exists
# most of the way around its ring. A real hole has a full ring; a spurious Hough
# vote from crossing dimension lines does not. Threshold adaptation was REFUTED
# (no setting worked on both thin-line and busy drawings — the problem was never
# line weight, it was Hough voting on non-circular structure). Verification fixes
# it directly: measured, it removed ALL synthetic false circles (0/72) while
# lifting exact-count 52%->58% on real drawings at the same accumulator.
VERIFY_CANDIDATES = os.environ.get("FACTORY_CIRCLE_VERIFY", "1") == "1"
SUPPORT_MIN = _frac("FACTORY_CIRCLE_SUPPORT_MIN", 0.8)   # fraction of the ring that must have an edge
VERIFY_SAMPLES = int(_frac("FACTORY_CIRCLE_VERIFY_SAMPLES", 36))  # points sampled around the ring
TOL_R_FRAC = _frac("FACTORY_CIRCLE_TOL_R_FRAC", 0.20)    # an edge counts if within this·radius


@dataclass
class DetectedCircle:
    cx: float
    cy: float
    radius: float
    page: int = 1


@dataclass
class CircleParseResult:
    circles: list[DetectedCircle] = field(default_factory=list)
    available: bool = False  # False when OpenCV is absent → caller keeps the VLM count
    raw_count: int = 0       # before concentric merge (diagnostics)

    @property
    def count(self) -> int:
        return len(self.circles)


def _verify_candidates(
    candidates: "list[tuple[float, float, float]]",
    edges,
    *,
    support_min: float,
    n_samples: int,
    tol_r_frac: float,
) -> "list[tuple[float, float, float]]":
    """Keep only candidates whose ring is backed by a real edge most of the way round.

    Distance-transform the edge map once (distance to the nearest edge), then for each
    candidate sample ``n_samples`` points evenly around its perimeter and require that a
    fraction ``support_min`` of them sit within ``tol_r_frac·radius`` of an edge. A real
    hole's ring passes; a phantom Hough centre from crossing dimension lines does not.

    (A stricter gradient-radial variant — require each ring edge's gradient to point
    radially — was built and measured: it improved synthetic feature-count 51%->68% but
    REGRESSED real drawings, ParaCAD recall 92%->89% and exact 57%->45%, because real
    anti-aliased rings do not give cleanly radial gradients at the sampled band. Refuted
    for the real target; edge-support is the better default. See report §23.10.)
    """
    if not candidates:
        return candidates
    h, w = edges.shape[:2]
    dt = cv2.distanceTransform(255 - edges, cv2.DIST_L2, 3)
    ang = np.linspace(0.0, 2.0 * np.pi, n_samples, endpoint=False)
    ca, sa = np.cos(ang), np.sin(ang)
    kept: list[tuple[float, float, float]] = []
    for cx, cy, r in candidates:
        tol = max(1.5, r * tol_r_frac)
        xs = np.round(cx + r * ca).astype(int)
        ys = np.round(cy + r * sa).astype(int)
        on = (xs >= 0) & (xs < w) & (ys >= 0) & (ys < h)
        if int(on.sum()) < n_samples * 0.5:   # ring mostly off-image → not a real feature
            continue
        support = float(np.mean(dt[ys[on], xs[on]] <= tol))
        if support >= support_min:
            kept.append((cx, cy, r))
    return kept


def _merge_concentric(raw: "list[tuple[float, float, float]]", merge_dist: float) -> list[DetectedCircle]:
    """Collapse circles sharing a centre into one feature, keeping the largest radius.

    A hole is often drawn as an inner bore + an outer callout ring (2 concentric
    circles) or a counterbore (2 steps) — all ONE manufacturing feature. Sorted
    largest-first so the retained radius is the outer extent.
    """
    kept: list[DetectedCircle] = []
    for cx, cy, r in sorted(raw, key=lambda c: -c[2]):
        if any((cx - k.cx) ** 2 + (cy - k.cy) ** 2 <= merge_dist ** 2 for k in kept):
            continue
        kept.append(DetectedCircle(cx=float(cx), cy=float(cy), radius=float(r)))
    return kept


def detect_circles(
    image_path: Path | None,
    *,
    page: int = 1,
    accumulator_threshold: float | None = None,
    canny_high: float | None = None,
    min_radius_frac: float | None = None,
    max_radius_frac: float | None = None,
    min_dist_frac: float | None = None,
    concentric_frac: float | None = None,
    verify: bool | None = None,
    support_min: float | None = None,
) -> CircleParseResult:
    """Detect circular features. Counts + positions only — diameter stays OCR's.

    Every knob defaults to its env-configured module value; the explicit kwargs
    let a caller (or a test) override without touching the environment. Returns
    ``available=False`` (empty) when OpenCV is missing or the image is unreadable,
    so the caller distinguishes "no circles found" from "detector not installed"
    and keeps the VLM's count in the latter case.
    """
    if cv2 is None or np is None or image_path is None or not Path(image_path).is_file():
        return CircleParseResult(available=False)

    acc = ACCUMULATOR_THRESHOLD if accumulator_threshold is None else accumulator_threshold
    canny = CANNY_HIGH if canny_high is None else canny_high
    min_r = MIN_RADIUS_FRAC if min_radius_frac is None else min_radius_frac
    max_r = MAX_RADIUS_FRAC if max_radius_frac is None else max_radius_frac
    min_d = MIN_DIST_FRAC if min_dist_frac is None else min_dist_frac
    conc = CONCENTRIC_FRAC if concentric_frac is None else concentric_frac
    do_verify = VERIFY_CANDIDATES if verify is None else verify
    supp = SUPPORT_MIN if support_min is None else support_min

    img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return CircleParseResult(available=False)

    short = float(min(img.shape[:2]))
    if short <= 0:
        return CircleParseResult(available=True)

    img = cv2.medianBlur(img, 3)
    found = cv2.HoughCircles(
        img,
        cv2.HOUGH_GRADIENT,
        dp=1.0,
        minDist=max(1.0, short * min_d),
        param1=canny,
        param2=acc,
        minRadius=int(short * min_r),
        maxRadius=int(short * max_r),
    )
    if found is None:
        return CircleParseResult(available=True, circles=[], raw_count=0)

    # HoughCircles returns (1, N, 3) on OpenCV 4 and (N, 3) on OpenCV 5, so `found[0]`
    # is every circle on one and a SINGLE circle on the other. Reshaping reads both.
    raw = [(float(x), float(y), float(r))
           for x, y, r in np.asarray(found).reshape(-1, 3)]
    candidates = raw
    if do_verify:
        edges = cv2.Canny(img, canny / 2.0, canny)
        candidates = _verify_candidates(
            raw, edges, support_min=supp, n_samples=VERIFY_SAMPLES, tol_r_frac=TOL_R_FRAC
        )
    merged = _merge_concentric(candidates, merge_dist=short * conc)
    return CircleParseResult(available=True, circles=merged, raw_count=len(raw))
