"""Bind printed diameter callouts to loop candidates — and recover mm/px from the binding.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY THIS IS THE DECIDING STEP. ``ink_loops`` proposes every closed region the ink bounds and
deliberately does not say which is the part, because enclosure cannot tell a boundary from a
bore (``PHASE2-INK-LANE-DIAGNOSIS-2026-09-05.md``). The drawing can: ``Ø61`` names the outer
circle and ``Ø50`` the bore. This binds the printed number to the geometry.

WHAT IT BUYS BEYOND NAMING. A bound diameter recovers **mm per pixel** with no dimension line
at all — 61 mm over a 949 px circle. That matters: ``ink_dimensions`` needs extension lines at
both ends of a span and reaches two or more spans on only **45 %** of the real corpus, while a
Ø callout needs neither. Every further candidate is then cross-checked at that scale, and a
disagreement is recorded rather than averaged away.

THE CONTRACT. A candidate nothing binds to is **not a part**. This module returns no boundary
rather than the largest candidate — falling back to size is exactly how the refuted lane
returned the ring's bore, and it must not survive into the replacement.

TRUST. OCR owns the number, the ink owns the geometry, and neither is invented here: a
binding is only ever a pairing of a read number with a measured pixel diameter.
"""
from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any


def _ascii(text: str) -> str:
    r"""Full-width digits and punctuation to ASCII.

    Japanese OCR returns ``２０`` and ``ｔ=３.0`` as often as ``20`` and ``t=3.0`` — measured
    on the real corpus, where a page's bare numbers were mostly full-width and therefore
    invisible to every ``\d`` in the pipeline. NFKC is the standard fold and it is applied
    here, at the parse, so a number is read the same whichever form the sheet used.
    """
    return unicodedata.normalize("NFKC", text or "")

#: A candidate this round or rounder may carry a diameter. A 0.75-circularity blob is not
#: a circle; binding Ø to it would be the guess this lane exists to avoid.
MIN_CIRCULARITY = float(os.environ.get("FACTORY_LOOP_BIND_MIN_CIRC", "0.80") or 0.80)
#: Two scales agree within this, or the page gets a conflict rather than an average.
SCALE_TOL = float(os.environ.get("FACTORY_LOOP_BIND_SCALE_TOL", "0.02") or 0.02)

#: ``Ø61`` · ``φ61`` · ``⌀61`` · ``9-Ø4.5`` · ``2-φ6``. The count prefix is kept: it says how
#: many of that circle to expect, which is the check on a hole pattern.
_DIA = re.compile(
    r"(?:(?P<count>\d{1,3})\s*[-x×]\s*)?[ØøφΦ⌀]\s*(?P<value>\d{1,4}(?:\.\d{1,3})?)"
)


@dataclass(frozen=True)
class DiameterCallout:
    text: str
    value_mm: float
    count: int
    bbox: tuple[float, float, float, float] | None = None  # page pixels


@dataclass(frozen=True)
class Binding:
    callout: DiameterCallout
    target_id: str
    #: ``boundary`` (a candidate's outer edge) or ``inner`` (a region inside one).
    target_kind: str
    measured_px: float
    mm_per_px: float
    #: How many targets of that size the page carries, against the callout's own count.
    matched_count: int


@dataclass(frozen=True)
class BindingResult:
    boundary_id: str | None
    mm_per_px: float | None
    bindings: list[Binding] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def bound(self) -> bool:
        return self.boundary_id is not None


def parse_diameters(texts: list[str] | list[dict[str, Any]]) -> list[DiameterCallout]:
    """Diameter callouts from OCR regions (dicts with ``text``/``bbox``) or bare strings."""
    out: list[DiameterCallout] = []
    for item in texts or []:
        if isinstance(item, dict):
            raw, bbox = _ascii(str(item.get("text") or "")), item.get("bbox")
        else:
            raw, bbox = _ascii(str(item)), None
        for m in _DIA.finditer(raw):
            try:
                value = float(m.group("value"))
            except (TypeError, ValueError):
                continue
            if value <= 0:
                continue
            count = int(m.group("count")) if m.group("count") else 1
            box = None
            if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
                try:
                    box = tuple(float(v) for v in bbox)  # type: ignore[assignment]
                except (TypeError, ValueError):
                    box = None
            out.append(DiameterCallout(text=m.group(0), value_mm=value, count=count, bbox=box))
    return out


def _targets(candidates) -> list[tuple[str, str, float, float]]:
    """``(id, kind, measured_px, circularity)`` for every bindable circle on the page."""
    rows: list[tuple[str, str, float, float]] = []
    for c in candidates:
        rows.append((c.id, "boundary", c.centerline_d_px or c.enclosing_d_px, c.circularity))
        for i, r in enumerate(c.inner_regions):
            rows.append((f"{c.id}.in{i + 1}", "inner", r.enclosing_d_px, r.circularity))
    return rows


def bind_diameters(candidates, callouts: list[DiameterCallout]) -> BindingResult:
    """Bind the largest diameter to the roundest candidate that fits it, then measure the
    page at that scale and bind what is left. Returns no boundary when nothing binds."""
    notes: list[str] = []
    if not candidates:
        return BindingResult(None, None, [], ["no_candidates"])
    if not callouts:
        return BindingResult(None, None, [], ["no_diameter_callouts"])

    rows = _targets(candidates)
    circles = [r for r in rows if r[3] >= MIN_CIRCULARITY and r[2] > 0]
    if not circles:
        notes.append(f"no_circular_target(min_circ={MIN_CIRCULARITY})")
        return BindingResult(None, None, [], notes)

    # The largest printed diameter names the outermost circle: a bore is never the biggest
    # number on a part. Anchor the scale there, then everything else is a check.
    anchor_callout = max(callouts, key=lambda c: c.value_mm)
    anchor_target = max(circles, key=lambda r: r[2])
    if anchor_target[1] != "boundary":
        # The roundest, largest circle is an inner region: the boundary is not circular
        # (a plate with a big bore). Say so rather than promoting a hole to the outline.
        notes.append("largest_circle_is_inner")
        return BindingResult(None, None, [], notes)

    mm_per_px = anchor_callout.value_mm / anchor_target[2]
    bindings = [
        Binding(
            callout=anchor_callout,
            target_id=anchor_target[0],
            target_kind="boundary",
            measured_px=anchor_target[2],
            mm_per_px=mm_per_px,
            matched_count=1,
        )
    ]
    notes.append(f"anchor={anchor_callout.text}->{anchor_target[0]} mm_per_px={mm_per_px:.5f}")

    used = {anchor_target[0]}
    for callout in sorted(callouts, key=lambda c: -c.value_mm):
        if callout is anchor_callout:
            continue
        want_px = callout.value_mm / mm_per_px
        matches = [
            r for r in circles
            if r[0] not in used and abs(r[2] - want_px) <= max(2.0, SCALE_TOL * want_px * 3)
        ]
        if not matches:
            notes.append(f"unbound={callout.text}(want {want_px:.0f}px)")
            continue
        best = min(matches, key=lambda r: abs(r[2] - want_px))
        same = [r for r in matches if abs(r[2] - best[2]) <= max(2.0, 0.1 * best[2])]
        for r in same[: callout.count]:
            used.add(r[0])
        bindings.append(
            Binding(
                callout=callout,
                target_id=best[0],
                target_kind=best[1],
                measured_px=best[2],
                mm_per_px=callout.value_mm / best[2],
                matched_count=len(same),
            )
        )
        if callout.count != len(same):
            notes.append(f"count_mismatch={callout.text} sheet={callout.count} ink={len(same)}")

    # every binding implies a scale; they must agree or the page is not to one scale
    scales = [b.mm_per_px for b in bindings]
    spread = (max(scales) - min(scales)) / mm_per_px if mm_per_px else 0.0
    if spread > SCALE_TOL:
        notes.append(f"scale_conflict spread={spread:.3f}")
    else:
        notes.append(f"scale_agrees spread={spread:.3f}")
    return BindingResult(anchor_target[0], mm_per_px, bindings, notes)


# ── linear callouts ─────────────────────────────────────────────────────────
#
# Spec §4 item 4. Most drawings are not rings: a plate carries 150 and 90, not Ø61, so
# diameter binding alone reaches very few sheets. The kernel already knows how to bind a
# linear number to an outline — ``bind_plate_extent`` takes the width from the horizontal
# band and the height from the vertical one — so this does not reimplement any of it. It
# offers each loop candidate as an outline and asks the same question.
#
# WHAT IT ADDS. A binding to a bbox implies a scale on EACH axis, and a drawing is to one
# scale, so the two must agree. That single check does what area ranking could not: it
# tells a candidate that genuinely carries those dimensions from one that merely sits near
# them. A page whose axes disagree is recorded, never averaged.

#: Two axes of one candidate agree within this, or the candidate is not the thing those
#: numbers dimension. The bbox is the stroke's outer edge and the numbers are to its
#: centreline, so a little slack is physical, not statistical.
AXIS_AGREE = float(os.environ.get("FACTORY_LOOP_BIND_AXIS_AGREE", "0.08") or 0.08)


@dataclass(frozen=True)
class CandidateExtent:
    candidate_id: str
    width_mm: float | None
    height_mm: float | None
    mm_per_px_x: float | None
    mm_per_px_y: float | None
    #: ``|sx - sy| / mean`` — 0 when both axes imply the same scale.
    skew: float | None
    axes_bound: int
    notes: tuple[str, ...] = ()

    @property
    def consistent(self) -> bool:
        return self.axes_bound == 2 and self.skew is not None and self.skew <= AXIS_AGREE

    @property
    def mm_per_px(self) -> float | None:
        vals = [v for v in (self.mm_per_px_x, self.mm_per_px_y) if v]
        return sum(vals) / len(vals) if vals else None


def bind_linears(candidates, linears, *, page: int = 1) -> list[CandidateExtent]:
    """Every candidate offered to ``bind_plate_extent`` as an outline. Never raises."""
    try:
        from factory_kernel.dimension_binding import bind_plate_extent
    except Exception as exc:  # noqa: BLE001
        return []
    out: list[CandidateExtent] = []
    for c in candidates:
        try:
            eb = bind_plate_extent(c.bbox, linears, page=page)
        except Exception:  # noqa: BLE001 — one bad candidate never stops the sweep
            continue
        w = eb.width.value if eb.width else None
        h = eb.height.value if eb.height else None
        # the bbox is the stroke's OUTER edge; a dimension is drawn to its centreline
        px_w = max(1e-6, (c.px_bbox[2] - c.px_bbox[0]) - c.stroke_px)
        px_h = max(1e-6, (c.px_bbox[3] - c.px_bbox[1]) - c.stroke_px)
        sx = (w / px_w) if w else None
        sy = (h / px_h) if h else None
        skew = None
        if sx and sy:
            mean = (sx + sy) / 2.0
            skew = abs(sx - sy) / mean if mean else None
        out.append(
            CandidateExtent(
                candidate_id=c.id, width_mm=w, height_mm=h,
                mm_per_px_x=sx, mm_per_px_y=sy, skew=skew,
                axes_bound=int(w is not None) + int(h is not None),
                notes=tuple(eb.notes),
            )
        )
    return out


def choose_boundary(
    candidates, callouts: list[DiameterCallout] | None = None, linears=None, *, page: int = 1
) -> BindingResult:
    """The lane's answer: a diameter-bound circle, else the candidate whose two axes are
    bound by linear callouts AND agree on a scale. No evidence, no boundary."""
    callouts = list(callouts or [])
    linears = list(linears or [])
    notes: list[str] = []

    if callouts:
        dia = bind_diameters(candidates, callouts)
        if dia.bound:
            return dia
        notes += [f"diameter:{n}" for n in dia.notes]

    extents = bind_linears(candidates, linears, page=page)
    consistent = [e for e in extents if e.consistent]
    if not consistent:
        two = [e for e in extents if e.axes_bound == 2]
        if two:
            best = min(two, key=lambda e: e.skew if e.skew is not None else 9.9)
            notes.append(
                f"axes_disagree={best.candidate_id} skew={best.skew:.3f}>{AXIS_AGREE}"
            )
        else:
            notes.append(f"no_candidate_with_two_axes(of {len(extents)})")
        return BindingResult(None, None, [], notes)

    # Several candidates may each bind two agreeing axes — a part and its side view. The
    # one whose axes agree most closely is the one those numbers actually dimension.
    best = min(consistent, key=lambda e: e.skew if e.skew is not None else 9.9)
    if len(consistent) > 1:
        notes.append(f"consistent_candidates={len(consistent)}")
    notes.append(
        f"linear={best.candidate_id} {best.width_mm}x{best.height_mm}mm skew={best.skew:.3f}"
    )
    return BindingResult(best.candidate_id, best.mm_per_px, [], notes)


#: A bare linear dimension: a number alone in its own OCR box. Anything carrying a unit,
#: a diameter mark or a gauge letter is not a plain extent and is left to the readers that
#: own those forms.
_BARE = re.compile(r"^\s*(\d{1,4}(?:\.\d{1,2})?)\s*$")


def parse_linears(items, page_px: tuple[float, float], *, page: int = 1):
    """OCR regions → ``PositionedLinear``, full-width digits folded to ASCII first.

    Returns ``[]`` rather than raising when the kernel is unavailable, so a caller that
    only wants diameters never has to care.
    """
    try:
        from factory_kernel.dimension_binding import PositionedLinear
    except Exception:  # noqa: BLE001
        return []
    w, h = float(page_px[0]), float(page_px[1])
    if w <= 0 or h <= 0:
        return []
    out = []
    for it in items or []:
        text = _ascii(str(it.get("text") or "")) if isinstance(it, dict) else _ascii(str(it))
        bbox = it.get("bbox") if isinstance(it, dict) else None
        m = _BARE.match(text)
        if not m or not bbox or len(bbox) != 4:
            continue
        try:
            value = float(m.group(1))
            x0, y0, x1, y1 = (float(v) for v in bbox)
        except (TypeError, ValueError):
            continue
        if value <= 0 or value > 9999 or x1 <= x0 or y1 <= y0:
            continue
        out.append(
            PositionedLinear(
                value=value,
                bbox=(x0 / w, y0 / h, x1 / w, y1 / h),
                page=page,
                region_id=str(it.get("id")) if isinstance(it, dict) and it.get("id") else None,
            )
        )
    return out
