"""Cap what the vision model enumerated to what the drawing can support.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY (STL-RESCORE-2026-09-04, pass C, ``complex_drawing_1``). The VLM read the plate
exactly — 495 x 660 x 6, the customer's STL — and then enumerated 152 holes in a
4 x 38 grid stepping 20 mm to y = 760 on a 660-tall plate. The sheet supports five.
``FEATURE_BUDGET=20`` is a sentence in the prompt, and a sentence is not a cap.
``easy_drawing_1`` did the same with 153 features. Both jobs died NO-CAD on
``holes_off_plate`` — the right verdict on the wrong question: it judged the runaway
tail, and the plate that was read correctly went out with it.

WHAT THIS IS. A deterministic pass over the parsed IR that removes ONLY what the
evidence refutes, and records exactly what it removed and why:

  1. duplicates   the same hole twice (centre within 0.5 mm, same diameter) is one hole.
  2. containment  a hole whose CENTRE lies outside the primary outline cannot be machined
                  into it. Tested in both the corner-origin and the centre-origin frame,
                  because the model does not say which it used; a hole is outside only
                  when it is outside in both. Skipped entirely when NO hole is inside —
                  then the FRAME is wrong, not the holes, and that is hole_normalize's
                  job, not this one's.
  3. overrun      when the sheet's own callouts (``5-φ9``, ``2x3-φ6``, a P.C.D count)
                  support N holes and the model produced far more than N, the surplus is
                  not evidence. The N kept are ranked by evidence — inside the outline
                  first, a diameter the sheet actually prints next, the model's own
                  emission order last (measured: it emits what it is sure of first) —
                  and the job carries a HARD clarify, so an operator confirms hole count
                  and positions before this is a part. With no callout at all the cap is
                  the feature budget the prompt already asked for.

WHAT IT IS NOT. It never adds, moves or re-sizes a hole (invariants #2/#3):
``hole_pattern`` and ``cv_live`` PLACE holes from evidence; this only refuses to carry an
enumeration the drawing cannot support. A borderline over-count (four callouts, six
holes) is left alone — two unlabelled holes are common; a hundred are not. And it never
makes a job worse than NO-CAD: when nothing applies the input dict is returned
unchanged, the same object, so a no-op is byte-identical by construction.

A grammar on the model's output (``vision/sketchir_grammar.py``) bounds the array so the
JSON closes. It cannot say which twenty of a runaway are real. This can, to the extent
the sheet can.
"""
from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field
from typing import Any

from factory_kernel.hole_normalize import _primary_disk, _primary_rect
from factory_kernel.hole_pattern import _STATED_HOLE, parse_hole_pattern

#: Same shape as ``verify._MULTI_FEATURE_CALLOUT`` plus ``の`` — the common JA-OCR misread
#: of a handwritten φ that ``hole_pattern`` already accepts. ``n-M8`` (tapped) and
#: ``n-R5`` (corner radii) are counted too: every extra count only RAISES the ceiling,
#: which is the safe direction for a cap.
#: The SIZE is part of the callout, not decoration: without it `2-Ø6` and `2-Ø8` are
#: the same token and a sheet with two hole sizes counts as one. With it, `2-Ø6` and
#: its own gloss `2 x Ø6` finally agree (RK01-00-002, 2026-09-11).
_COUNT_CALLOUT = re.compile(
    r"(\d+)\s*[-xX×－]\s*(?:[øØΦφの]\s*\d*(?:\.\d+)?|M\d+(?:\.\d+)?|R\d+(?:\.\d+)?)"
)
#: A diameter callout on its own — ``φ9``, ``Ø 12.5`` — one hole (or an outline) each.
#: ``の`` is deliberately NOT here: alone it is the most common particle in Japanese.
_PHI_VALUE = re.compile(r"[øØΦφ]\s*(\d+(?:\.\d+)?)")

DUP_CENTER_TOL_MM = 0.5
DUP_DIAMETER_REL = 0.01
#: Containment slack as a fraction of the outline's larger span — rounding, not policy.
CONTAIN_TOL_FRAC = 0.02
#: A printed φ "matches" a hole when within this relative band.
DIAMETER_MATCH_REL = 0.05
#: Over-count is "far more" than the evidence when it exceeds both of these.
OVERRUN_SLACK = 4
OVERRUN_FACTOR = 2.0


def max_features_default() -> int:
    """The budget the prompt asks for, so the cap and the ask cannot drift apart.

    Read at call time (not import) so a test or an operator can move it without
    re-importing the kernel.
    """
    from factory_kernel.switches import switch

    raw = switch("FACTORY_FEATURE_CAP_MAX", "") or os.environ.get(
        "FACTORY_QWEN9B_VL_FEATURE_BUDGET", "20"
    )
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = 20
    return max(1, value)


@dataclass
class CapReport:
    applied: bool = False
    holes_before: int = 0
    holes_after: int = 0
    expected_holes: int = 0
    evidence: list[str] = field(default_factory=list)
    dropped_impossible: int = 0
    dropped_duplicates: int = 0
    dropped_outside: int = 0
    dropped_overrun: int = 0
    dropped_features_overrun: int = 0
    outline: str | None = None
    notes: list[str] = field(default_factory=list)
    clarify: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "applied": self.applied,
            "holes_before": self.holes_before,
            "holes_after": self.holes_after,
            "expected_holes": self.expected_holes,
            "evidence": list(self.evidence),
            "dropped_duplicates": self.dropped_duplicates,
            "dropped_outside": self.dropped_outside,
            "dropped_overrun": self.dropped_overrun,
            "dropped_features_overrun": self.dropped_features_overrun,
            "outline": self.outline,
            "notes": list(self.notes),
        }


# ── evidence ──────────────────────────────────────────────────────────────────


def expected_hole_count(ocr_text: str) -> tuple[int, list[str]]:
    """How many holes the sheet's own text supports, and the strings that say so.

    Counted callouts (``4-φ7``) contribute their count; a bare ``φ9`` contributes one
    hole, because it labels SOMETHING round and the cap must never undercount. The
    hole-pattern parser's count is a floor, not a replacement: it reads the FIRST
    callout, this reads all of them.
    """
    from factory_kernel.verify import _RADIUS_CALLOUT, _callout_token

    text = ocr_text or ""
    evidence: list[str] = []
    counted = 0
    counted_spans: list[tuple[int, int]] = []
    # A CALLOUT IS A STATEMENT, AND A RADIUS IS NOT A HOLE -- the same two rules
    # `verify._expected_feature_count` carries, asked here through the same helpers so
    # the two counters cannot drift apart again. MEASURED 2026-09-11 on RK01-00-002:
    # this one answered TWELVE for a plate with four holes, because the doc lane writes
    # `2-Ø6 (2 x Ø6)` -- one statement in two spellings, counted twice -- and because
    # `4-R3`, the plate's corner radii, counted as four more.
    seen: set[str] = set()
    for m in _COUNT_CALLOUT.finditer(text):
        raw = m.group(0).strip()
        if _RADIUS_CALLOUT.fullmatch(raw):
            counted_spans.append(m.span())  # still not a standalone φ
            continue
        token = _callout_token(raw)
        if token in seen:
            counted_spans.append(m.span())
            continue
        try:
            n = int(m.group(1))
        except (TypeError, ValueError):
            continue
        if 1 <= n <= 64:
            seen.add(token)
            counted += n
            evidence.append(raw)
            counted_spans.append(m.span())
    standalone = 0
    stated_spans = [m.span() for m in _STATED_HOLE.finditer(text)]
    for m in _PHI_VALUE.finditer(text):
        start = m.start()
        # The φ of a counted callout sits inside that callout's span; skip it.
        if any(s <= start < e for s, e in counted_spans):
            continue
        # `穴はφ13` / `5φ穴` is a SIZE, not a count of one. Same skip as n-φ.
        if any(s <= start < e for s, e in stated_spans):
            continue
        standalone += 1
    pattern = parse_hole_pattern(text)
    total = max(counted + standalone, pattern.count)
    if pattern.count and pattern.evidence:
        for ev in pattern.evidence:
            if ev not in evidence:
                evidence.append(ev)
    return total, evidence


def printed_diameters(ocr_text: str) -> list[float]:
    vals: list[float] = []
    for m in _PHI_VALUE.finditer(ocr_text or ""):
        try:
            vals.append(float(m.group(1)))
        except (TypeError, ValueError):
            continue
    return vals


def stated_hole_sizes(ocr_text: str) -> list[float]:
    """Every hole size the sheet STATES, in whichever way it spells one.

    `printed_diameters` reads the φ spelling only. A drawing states a size just as
    definitely with a counted callout -- `4-φ7`, `2-6.6キリ`, `4-M8` -- and this kernel
    already models a thread at its NOMINAL (`ir_from_constraints`, `diameter_source =
    thread_nominal`), so there is no second convention to invent here.

    MEASURED 2026-09-12 on an 80 x 80 flange whose taps are called out `4-M8タップ` and
    `4-M5タップ` and which carries no φ for them at all. The CV lane had no stated size to
    check its rings against, so eight holes of two known sizes reached the operator as
    the pixels they happened to measure: 8.2, 8.41, 5.6, 5.75, 4.31. A measurement is
    rank-4 evidence and a printed callout rank 5 -- the sheet outranks the ruler.

    Nearest-match within the caller's tolerance is what does the snapping, so a sheet
    carrying several sizes still resolves each ring to the one it is actually near.
    """
    from factory_kernel.hole_pattern import parse_counted_hole_callouts
    from factory_kernel.merge import normalize_symbols

    ocr_text = normalize_symbols(ocr_text or "")
    vals = list(printed_diameters(ocr_text))
    vals.extend(c.diameter for c in parse_counted_hole_callouts(ocr_text or ""))
    out: list[float] = []
    for v in vals:
        if v > 0 and not any(abs(v - u) < 1e-6 for u in out):
            out.append(v)
    return out


# ── geometry ──────────────────────────────────────────────────────────────────


def _center(h: dict[str, Any]) -> tuple[float, float] | None:
    c = h.get("center")
    if not isinstance(c, (list, tuple)) or len(c) < 2:
        return None
    try:
        return float(c[0]), float(c[1])
    except (TypeError, ValueError):
        return None


def _diameter(h: dict[str, Any]) -> float:
    try:
        return float(h.get("diameter") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _inside_rect_frames(
    c: tuple[float, float], rect: dict[str, Any]
) -> tuple[bool, bool]:
    """(inside the corner-origin frame, inside the centre-origin frame)."""
    try:
        w, h = float(rect.get("width") or 0), float(rect.get("height") or 0)
    except (TypeError, ValueError):
        return False, False
    if w <= 0 or h <= 0:
        return False, False
    corner = rect.get("corner") or [0.0, 0.0]
    try:
        x0, y0 = float(corner[0]), float(corner[1])
    except (TypeError, ValueError, IndexError):
        x0, y0 = 0.0, 0.0
    tol = CONTAIN_TOL_FRAC * max(w, h)
    hx, hy = c
    corner_frame = (x0 - tol <= hx <= x0 + w + tol) and (y0 - tol <= hy <= y0 + h + tol)
    centre_frame = (-w / 2 - tol <= hx <= w / 2 + tol) and (-h / 2 - tol <= hy <= h / 2 + tol)
    return corner_frame, centre_frame


def _inside_disk_frames(
    c: tuple[float, float], disk: dict[str, Any]
) -> tuple[bool, bool]:
    """(inside around the disk's stated centre, inside around the origin)."""
    try:
        r = float(disk.get("diameter") or 0) / 2.0
    except (TypeError, ValueError):
        return False, False
    if r <= 0:
        return False, False
    dc = disk.get("center") or [0.0, 0.0]
    try:
        cx, cy = float(dc[0]), float(dc[1])
    except (TypeError, ValueError, IndexError):
        cx, cy = 0.0, 0.0
    tol = CONTAIN_TOL_FRAC * 2 * r
    hx, hy = c
    stated = math.hypot(hx - cx, hy - cy) <= r + tol
    origin = math.hypot(hx, hy) <= r + tol
    return stated, origin


def _containment(
    holes: list[dict[str, Any]], outline: dict[str, Any] | None, kind: str | None
) -> list[tuple[bool, bool] | None]:
    """Per hole: (inside primary frame, inside alternate frame), or None = untestable."""
    out: list[tuple[bool, bool] | None] = []
    for h in holes:
        c = _center(h)
        if c is None or outline is None:
            out.append(None)
        elif kind == "rect":
            out.append(_inside_rect_frames(c, outline))
        elif kind == "circle":
            out.append(_inside_disk_frames(c, outline))
        else:
            out.append(None)
    return out


# ── the cap ───────────────────────────────────────────────────────────────────


def _outline_span(outline: dict[str, Any] | None, kind: str | None) -> float | None:
    """The largest hole the outline could possibly contain, or ``None`` if unknown.

    For a rectangle that is its SHORTER side: a hole wider than that cannot be cut from
    the stock whatever its centre. For a disk it is the disk's diameter.
    """
    if not isinstance(outline, dict):
        return None
    try:
        if kind == "rect":
            w = float(outline.get("width") or 0.0)
            h = float(outline.get("height") or 0.0)
            return min(w, h) if w > 0 and h > 0 else None
        if kind == "circle":
            d = float(outline.get("diameter") or 0.0)
            return d if d > 0 else None
    except (TypeError, ValueError):
        return None
    return None


def _is_dup(a: dict[str, Any], b: dict[str, Any]) -> bool:
    ca, cb = _center(a), _center(b)
    if ca is None or cb is None:
        return False
    if math.hypot(ca[0] - cb[0], ca[1] - cb[1]) > DUP_CENTER_TOL_MM:
        return False
    da, db = _diameter(a), _diameter(b)
    if da <= 0 or db <= 0:
        return da == db
    return abs(da - db) / max(da, db) <= DUP_DIAMETER_REL


def _outline_longest(outline: dict[str, Any] | None, kind: str | None) -> float | None:
    """The outline's LONGEST straight span (a rectangle's longer side, a disk's diameter), or ``None``."""
    if not isinstance(outline, dict):
        return None
    try:
        if kind == "rect":
            w, h = float(outline.get("width") or 0.0), float(outline.get("height") or 0.0)
            return max(w, h) if w > 0 and h > 0 else None
        if kind == "circle":
            d = float(outline.get("diameter") or 0.0)
            return d if d > 0 else None
    except (TypeError, ValueError):
        return None
    return None


def _pitch_chain_count(ir: dict[str, Any], holes: list[dict[str, Any]], span: float | None) -> tuple[int, str]:
    """``(holes, note)`` a printed pitch chain on this IR's holes implies, or ``(0, "")``.

    A chain is one linear value read at least twice on the holes (`80` six times between two margins): k
    repeats imply k + 1 holes, never more than fit -- (n - 1) x pitch within the outline's longest span.
    """
    if not span or span <= 0:
        return 0, ""
    ids = {str(h.get("id") or "") for h in holes}
    runs: dict[float, int] = {}
    for d in ir.get("dimensions") or []:
        if not isinstance(d, dict) or str(d.get("type") or d.get("kind") or "linear") != "linear":
            continue
        target = str(d.get("target") or "").split(".")[0]
        try:
            v = round(float(d.get("value")), 2)
        except (TypeError, ValueError):
            continue
        if target in ids and 0 < v < span:
            runs[v] = runs.get(v, 0) + 1
    best, note = 0, ""
    for v, k in runs.items():
        if k < 2:
            continue
        n = min(k + 1, int(math.floor(span / v + 1e-9)) + 1)
        if n > best:
            best, note = n, f"pitch {v:g} printed {k}x on the holes -> {n} on a {span:g} mm span"
    return best, note


def _overrun_threshold(expected: int, budget: int) -> int:
    if expected >= 1:
        return max(expected + OVERRUN_SLACK, int(math.ceil(expected * OVERRUN_FACTOR)))
    return budget


def cap_features(
    ir: dict[str, Any],
    *,
    ocr_text: str = "",
    max_features: int | None = None,
) -> tuple[dict[str, Any], CapReport]:
    """Return ``(ir, report)``. The SAME ``ir`` object comes back when nothing applied."""
    report = CapReport()
    budget = max(1, int(max_features) if max_features is not None else max_features_default())
    features_in = [f for f in (ir.get("features") or []) if isinstance(f, dict)]
    holes = [f for f in features_in if str(f.get("kind") or "").lower() == "hole"]
    others = [f for f in features_in if str(f.get("kind") or "").lower() != "hole"]
    report.holes_before = len(holes)
    if not features_in:
        report.holes_after = 0
        return ir, report

    entities = [e for e in (ir.get("entities") or []) if isinstance(e, dict)]
    outline: dict[str, Any] | None = _primary_rect(entities)
    outline_kind: str | None = "rect" if outline else None
    if outline is None:
        outline = _primary_disk(entities)
        outline_kind = "circle" if outline else None
    report.outline = outline_kind

    # 0. impossible size — a hole is a hole only if it fits in the part.
    #
    # MEASURED 2026-09-11 through the product API on RK01-00-002: the vision model
    # proposed a Ø38 hole in a plate 38 mm wide -- the part's own WIDTH offered as a
    # bore -- and it survived every rule here, because duplicate/containment/overrun all
    # ask about a hole's identity, position or count and none asks whether it could
    # exist. The job then reported `holes_off_plate`, which is the symptom: a hole as
    # wide as the stock has no centre that sits inside the material.
    #
    # This is geometry, not a reading, so it needs no callout to back it.
    span = _outline_span(outline, outline_kind)
    if span is not None and span > 0:
        survivors = []
        for h in holes:
            d = _diameter(h)
            if d <= 0 or d >= span:
                report.dropped_impossible += 1
                continue
            survivors.append(h)
        holes = survivors

    # 1. duplicates — keep the first of every identical pair.
    kept: list[dict[str, Any]] = []
    for h in holes:
        if any(_is_dup(h, k) for k in kept):
            report.dropped_duplicates += 1
            continue
        kept.append(h)
    holes = kept

    # 2. containment — only when the frame is demonstrably right for SOME hole.
    # And only against ONE body. The outline is the FIRST rect, so on an IR that still
    # holds two plates side by side every hole of the second plate is "outside" and was
    # dropped here, with nothing on the record but a counter (audit 2026-09-24, E6).
    add_bodies = {
        str(op.get("profile") or "")
        for op in (ir.get("ops") or [])
        if isinstance(op, dict) and str(op.get("op") or "add").lower() == "add"
    }
    frames = _containment(holes, outline, outline_kind)
    testable = [fr for fr in frames if fr is not None]
    any_inside = any(fr[0] or fr[1] for fr in testable)
    if len(add_bodies) > 1:
        report.notes.append("containment_skipped_several_bodies")
    elif testable and not any_inside:
        report.notes.append("containment_skipped_frame_mismatch")
    elif testable:
        survivors: list[dict[str, Any]] = []
        for h, fr in zip(holes, frames):
            if fr is not None and not (fr[0] or fr[1]):
                report.dropped_outside += 1
                continue
            survivors.append(h)
        holes = survivors
        frames = _containment(holes, outline, outline_kind)

    # 3. overrun — the sheet's callouts bound what the model may enumerate.
    expected, evidence = expected_hole_count(ocr_text)
    # A PRINTED PITCH CHAIN IS A COUNT TOO. MEASURED 2026-11-26 on 074-260302-7013-DUY's 18 x 500 strip: the
    # sheet says only `φ7` and `φ10` (2 holes by the callouts) and dimensions the row as `80` repeated. On one
    # GPU the model listed 2 holes and the pitch layout (`hole_normalize`) laid out all 7 from that chain; on
    # another it listed the 7 itself, and this cap -- blind to the chain the layout trusts -- cut them to 2.
    # The chain counts only as far as the plate can hold it: (n - 1) x pitch must fit its longest span.
    chained, chain_note = _pitch_chain_count(ir, holes, _outline_longest(outline, outline_kind))
    if chained > expected:
        expected = chained
        evidence = [*evidence, chain_note]
    report.expected_holes = expected
    report.evidence = evidence
    threshold = _overrun_threshold(expected, budget)
    if len(holes) > threshold:
        keep_n = expected if expected >= 1 else budget
        printed = printed_diameters(ocr_text)

        def _matches_printed(h: dict[str, Any]) -> bool:
            d = _diameter(h)
            return d > 0 and any(
                abs(d - p) / max(d, p) <= DIAMETER_MATCH_REL for p in printed if p > 0
            )

        ranked = sorted(
            range(len(holes)),
            key=lambda i: (
                0 if (frames[i] is not None and frames[i][0]) else 1,
                0 if _matches_printed(holes[i]) else 1,
                i,
            ),
        )
        keep_idx = sorted(ranked[:keep_n])
        report.dropped_overrun = len(holes) - len(keep_idx)
        holes = [holes[i] for i in keep_idx]
        ev = ", ".join(evidence[:4]) if evidence else "no hole callout on the sheet"
        report.clarify.append(
            {
                "code": "hole_count_overrun" if expected >= 1 else "feature_count_overrun",
                "message_en": (
                    f"The vision model enumerated {report.holes_before} holes; the drawing "
                    f"supports {expected if expected >= 1 else f'at most {budget} (no hole callout)'} "
                    f"({ev}). Kept the {len(holes)} best-supported — confirm hole count and "
                    "positions before generating."
                ),
                "message_ja": (
                    f"画像モデルが{report.holes_before}個の穴を列挙しましたが、図面の根拠は"
                    f"{expected if expected >= 1 else f'最大{budget}個（穴注記なし）'}（{ev}）です。"
                    f"根拠の強い{len(holes)}個のみ保持しました — 生成前に穴数と位置を確認してください。"
                ),
            }
        )

    # Non-hole features: the same runaway shape, bounded by the same budget.
    if len(others) > budget:
        report.dropped_features_overrun = len(others) - budget
        others = others[:budget]
        if not any(c["code"] == "feature_count_overrun" for c in report.clarify):
            report.clarify.append(
                {
                    "code": "feature_count_overrun",
                    "message_en": (
                        f"The vision model enumerated {len(others) + report.dropped_features_overrun} "
                        f"non-hole features; kept the first {budget}. Confirm features before generating."
                    ),
                    "message_ja": (
                        f"画像モデルが{len(others) + report.dropped_features_overrun}個の穴以外の"
                        f"フィーチャを列挙しました。先頭{budget}個のみ保持しました — 生成前に確認してください。"
                    ),
                }
            )

    report.holes_after = len(holes)
    dropped = (
        report.dropped_impossible
        + report.dropped_duplicates
        + report.dropped_outside
        + report.dropped_overrun
        + report.dropped_features_overrun
    )
    if dropped == 0:
        return ir, report

    report.applied = True
    # Preserve emission order across kinds: holes first is what the prompt teaches, but
    # the original interleaving is the model's, so rebuild from the survivors' identity.
    kept_ids = {id(h) for h in holes} | {id(o) for o in others}
    out = dict(ir)
    out["features"] = [f for f in features_in if id(f) in kept_ids]
    clarify = list(out.get("clarify") or [])
    present = {c.get("code") for c in clarify if isinstance(c, dict)}
    for c in report.clarify:
        if c["code"] not in present:
            clarify.append(dict(c))
            present.add(c["code"])
    out["clarify"] = clarify
    meta = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else {}
    meta["feature_cap"] = report.to_dict()
    # Cumulative across passes: the cap runs again after the extent is known, and that
    # report would otherwise overwrite the one that recorded the runaway. The overrun
    # note is re-derived from this count (standing_notes; audit 2026-09-24, A1).
    overrun = report.dropped_overrun + report.dropped_features_overrun
    if overrun:
        try:
            prior = int(meta.get("feature_cap_overrun") or 0)
        except (TypeError, ValueError):
            prior = 0
        meta["feature_cap_overrun"] = prior + overrun
    # A hole judged OUTSIDE the outline may be a real hole of a part this frame does not
    # describe, so its loss is recorded (E6). A duplicate is the same hole twice, and an
    # impossible one (as wide as the stock -- RK01's Ø38 in a 38 mm plate) could never
    # have been cut: neither is a hole the model lost.
    judged = report.dropped_outside
    if judged:
        try:
            prior = int(meta.get("feature_cap_dropped") or 0)
        except (TypeError, ValueError):
            prior = 0
        meta["feature_cap_dropped"] = prior + judged
    out["metadata"] = meta
    return out, report
