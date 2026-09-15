"""Where on a page the DRAWING is, from ink structure rather than from words.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. Page kind is decided from OCR text today, and text is the thing these faxes lose
first. MEASURED 2026-09-11 on the 9-page RFQ `192-260302-792-DUY-192`: page 5 states
three drill callouts and scored 0.0 — filed as a cover letter — because the scorer could
not see JIS drill notation. Every such misread has the same shape: the page was judged
by what the OCR happened to spell, and a drawn view is not made of words.

STATUS 2026-09-11: **NOT WIRED, AND NOT YET CORRECT.** Kept as a measured record of
what does not work, so the next attempt does not repeat it. Nothing imports this.

UPDATE 2026-09-15: **THE PROBLEM IN `WHY` ABOVE HAS AN ANSWER, AND IT IS NOT THIS ONE.**
`page_triage.py` asks the vision model what the page is -- three fields, upgrade-only,
fail-soft -- and `page_report` records `kind_source: text | looked`. `590-260625-9253-MH`
went from `kind: document` / `no_drawing_page_found` to `kind: drawing`. So a page whose
OCR text cannot classify it is now classified WITHOUT locating the drawn view at all:
"is this a drawing?" turned out to be a much smaller question than "where on the page is
the drawing?", and only the small one had to be answered to stop losing pages.

This file stays for the SECOND question, which is still open and still unsolved here:
CROPPING to the drawn view (what `view_crops` / `part_crops` do from other evidence).
If you pick that up, start from the closed-loops / arcs / witness-lines property named
below -- density, connectivity and line length are measured dead ends.

Three approaches were tried against the 9-page RFQ `192-260302-792-DUY-192` and all
three found the TITLE BLOCK instead of the drawn view. The overlay was rendered and
looked at, which is the only reason this is known:

  1. Laplacian energy per tile (the classic focus measure) — the densest ink on an
     engineering sheet is small text, so every page returned a box pinned to the
     bottom-right corner, ending exactly at the page edge.
  2. Largest connected component — a JIS sheet has a BORDER FRAME running the whole way
     round, so the biggest blob is the page itself (area_frac 0.989 on four pages).
     A morphological opening removes the frame, but not the problem.
  3. Long straight segments via HoughLinesP, on the theory that a drawn view is made of
     long strokes and text is not — but a RULED TABLE is also made of long straight
     lines, so the tolerance table and the parts table still win.

The distinguishing property is therefore NOT ink density, NOT connectivity and NOT line
length. A drawn view differs from a table in that its lines form CLOSED, non-rectangular
loops at varied angles, carries arcs and circles, and has dimension witness lines running
away from the geometry. Any next attempt should measure one of those instead.

WHAT IT OWNS. A REGION and a SCORE, nothing else. It never reads a number, never names a
feature, never returns a dimension. Under the product's TRUST law the deterministic
extractors own coordinates and the model reads and verifies; this sits below both — it
says "the drawing is over here", the same job `view_crops` and `part_crops` already do,
and every measurement still comes from the lanes that own measuring.

FAIL-SAFE. No cv2, an unreadable file, a blank page, any exception -> ``None`` and the
caller is exactly as it was. It can only ADD a region where there was none.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: Tiles across the short edge. 24 keeps a tile near ~60 px on the corpus's smallest
#: page (1695 x 1137) — big enough that a single glyph is not a "region", small enough
#: that a title block and a drawn view do not merge into one blob.
GRID = int(os.environ.get("FACTORY_DRAWING_REGION_GRID", "24"))
#: A tile counts as line-bearing when this fraction of its pixels lies on a long
#: segment. Absolute, not relative to the page: on a sheet whose view sits in one corner
#: the median tile is empty, so "N times the median" says nothing.
LINE_COVER_MIN = float(os.environ.get("FACTORY_DRAWING_REGION_COVER", "0.02"))
#: A drawn view occupies real area. Below this fraction of the page the "region" is a
#: stamp, a logo or a noise speck, and is refused.
MIN_AREA_FRAC = float(os.environ.get("FACTORY_DRAWING_REGION_MIN_AREA", "0.02"))
#: Longest edge the detector works at. Bigger buys nothing — this measures structure,
#: not glyphs — and a 9-page sweep has to stay cheap enough to run on every job.
WORK_EDGE = int(os.environ.get("FACTORY_DRAWING_REGION_EDGE", "1400"))


@dataclass
class DrawingRegion:
    """A rectangle in the ORIGINAL image's pixel space, plus how strong it looked."""

    x0: int
    y0: int
    x1: int
    y1: int
    score: float           # mean energy ratio inside the region
    area_frac: float       # fraction of the page the region covers
    page_energy: float     # the page's own median tile energy (the noise floor)

    @property
    def bbox(self) -> tuple[int, int, int, int]:
        return (self.x0, self.y0, self.x1, self.y1)

    def to_dict(self) -> dict[str, Any]:
        return {
            "bbox": list(self.bbox),
            "score": round(self.score, 3),
            "area_frac": round(self.area_frac, 4),
            "page_energy": round(self.page_energy, 3),
        }


def detect_drawing_region(image_path: Path | str) -> DrawingRegion | None:
    """The page's drawn area, or ``None``. Never raises."""
    try:
        import cv2
        import numpy as np
    except Exception:  # noqa: BLE001 — no cv2 is a missing capability, not a failure
        return None
    try:
        path = Path(image_path)
        if not path.is_file():
            return None
        img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if img is None or img.size == 0:
            return None

        full_h, full_w = img.shape[:2]
        scale = min(1.0, float(WORK_EDGE) / float(max(full_h, full_w)))
        if scale < 1.0:
            img = cv2.resize(
                img, (max(1, int(full_w * scale)), max(1, int(full_h * scale))),
                interpolation=cv2.INTER_AREA,
            )
        h, w = img.shape[:2]

        # LONG STRAIGHT LINES, not ink density. Raw Laplacian energy measures detail,
        # and the most detailed thing on an engineering sheet is the TITLE BLOCK — dense
        # small text out-scores sparse line work every time. MEASURED 2026-09-11: with
        # energy alone all nine pages of the RFQ returned a region pinned to the
        # bottom-right corner, ending exactly at the page edge. That is the title block,
        # not the view.
        #
        # A drawn view is made of long straight strokes; text is not. Rendering only the
        # long segments and measuring THOSE separates the two by construction.
        edges = cv2.Canny(img, 50, 150, apertureSize=3)
        min_len = max(20, int(max(h, w) * 0.05))
        segments = cv2.HoughLinesP(
            edges, 1, np.pi / 180, threshold=60,
            minLineLength=min_len, maxLineGap=6,
        )
        energy = np.zeros((h, w), dtype="float32")
        if segments is None or len(segments) == 0:
            return None
        for seg in segments[:4000]:
            # (N, 1, 4) on OpenCV 4, (N, 4) on OpenCV 5 -- flatten to read both.
            x_a, y_a, x_b, y_b = (int(v) for v in np.asarray(seg).reshape(-1)[:4])
            cv2.line(energy, (x_a, y_a), (x_b, y_b), 1.0, thickness=3)

        step_y = max(1, h // GRID)
        step_x = max(1, w // GRID)
        rows = max(1, h // step_y)
        cols = max(1, w // step_x)
        tiles = np.zeros((rows, cols), dtype="float32")
        for r in range(rows):
            for c in range(cols):
                block = energy[r * step_y:(r + 1) * step_y, c * step_x:(c + 1) * step_x]
                if block.size:
                    tiles[r, c] = float(block.mean())

        # `tiles` is now the FRACTION of a tile's pixels covered by long segments, so the
        # threshold is absolute, not a ratio to the page median: on a sheet whose lines
        # occupy a corner the median tile is 0, and "3x the median" is meaningless.
        floor = float(np.median(tiles))
        mask = (tiles >= LINE_COVER_MIN).astype("uint8")
        if not mask.any():
            return None

        # A JIS sheet has a BORDER FRAME: thin line work running the whole way round.
        # It is ink, it is connected, and it is bigger than anything drawn inside it, so
        # picking the largest component returned the entire page. MEASURED 2026-09-11 on
        # the 9-page RFQ: pages 2, 6, 7 and 9 all came back area_frac 0.989 — the frame,
        # not the view. An opening erases structures one tile wide (the frame, the ruled
        # lines of a parts table) and leaves the dense interior alone.
        opened = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), dtype="uint8"))
        if opened.any():
            mask = opened

        num, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        if num <= 1:
            return None
        # By total ENERGY, not by area. A drawn view is dense; a big sparse blob of
        # scanner speckle is not, and area alone cannot tell them apart.
        best_label, best_energy = 0, -1.0
        for label in range(1, num):
            total = float(tiles[labels == label].sum())
            if total > best_energy:
                best_label, best_energy = label, total
        if best_label == 0:
            return None
        ys, xs = np.where(labels == best_label)
        if ys.size == 0:
            return None

        y0 = int(ys.min()) * step_y
        y1 = min(h, (int(ys.max()) + 1) * step_y)
        x0 = int(xs.min()) * step_x
        x1 = min(w, (int(xs.max()) + 1) * step_x)
        area_frac = ((y1 - y0) * (x1 - x0)) / float(max(1, h * w))
        if area_frac < MIN_AREA_FRAC:
            return None

        comp = tiles[labels == best_label]
        score = float(comp.mean())

        # Back to ORIGINAL pixel space — the caller crops the full-resolution page.
        inv = 1.0 / scale if scale > 0 else 1.0
        return DrawingRegion(
            x0=max(0, int(x0 * inv)),
            y0=max(0, int(y0 * inv)),
            x1=min(full_w, int(x1 * inv)),
            y1=min(full_h, int(y1 * inv)),
            score=score,
            area_frac=area_frac,
            page_energy=floor,
        )
    except Exception as exc:  # noqa: BLE001
        # Spoken, not swallowed. A detector that cannot say it failed is indistinguishable
        # from a page with no drawing on it — the failure class this tree keeps repeating.
        print(f"[factory] drawing-region detect skipped: {type(exc).__name__}: {exc}",
              flush=True)
        return None


def page_ink_evidence(image_path: Path | str) -> dict[str, Any] | None:
    """A page's drawn-region evidence for the page report, or ``None``.

    Deliberately returns the measurement rather than a verdict: the report records what
    was measured, and the caller decides what a drawing is.
    """
    region = detect_drawing_region(image_path)
    return region.to_dict() if region else None
