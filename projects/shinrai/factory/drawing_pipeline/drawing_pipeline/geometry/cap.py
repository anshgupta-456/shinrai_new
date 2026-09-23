"""§6.9 — the CV pools, bounded by what the drawing can support.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

MEASURED 2026-09-22 on `143-260302-5738-NGN-HX`, both pages, real OCR:
**3398 and 3343 holes**. Those are circle FITS, not holes — `hough` alone
contributes 2652 of them, firing on glyphs, hatching and every arc of the
part. The `ir.json` that comes out is 2.8 MB and Stage 7 extrudes a solid
from it.

Ported by shape from `kernel/factory_kernel/feature_cap.py` (514 lines,
deleted in 97c28535), whose own note is the design: "a deterministic pass
that removes ONLY what the evidence refutes, and records exactly what it
removed and why". Five rules, in its order:

  0. impossible   a hole at least as wide as the stock has no centre that
                  sits in material. Geometry, so it needs no callout.
  1. duplicates   the same centre and the same radius is one hole.
  2. containment  a centre outside the outline cannot be machined into it,
                  SKIPPED when no hole is inside — then the OUTLINE is
                  wrong, and that is not this module's business.
  3. overrun      the sheet's `n-φ` callouts bound the count; with none,
                  the bound is the feature budget. Either way a HARD
                  clarify names what went.
  4. others       slots and cutouts, same runaway, same budget.

WHAT IT IS NOT. It never adds, moves or re-sizes anything. A pass that
removes nothing returns the input tuples UNCHANGED — the same objects — so
a no-op cannot make a job worse.

IN PIXELS, NOT MILLIMETRES. The source capped the parsed IR after a scale
existed. Here the pools are Stage 3 output and `px_per_mm` is frequently
`None` (measured: on both pages of the sheet above). Every rule that needs
a length is therefore expressed in pixels: the duplicate tolerance through
the dpi, containment and impossibility against the outline's own pixels.
Nothing here needs a scale, which is why it can run before one exists.
"""
from __future__ import annotations

import math
import os
import re

#: Two fits this close together, at the same size, are one hole.
DUP_CENTRE_TOL_MM = 0.5
#: How much two co-centred fits may differ in radius and still be ONE ring.
#:
#: The source used 0.01, and that is right for what it capped: a VLM STATES
#: a diameter, so a repeat is literally the same number. A CV producer
#: MEASURES one, and three of them fitting the same drawn ring disagree.
#: MEASURED on the `cad_ink` golden — a single 18 px circle on a blank page
#: — hough, ransac and the ellipse lane return 18.44, 18.70 and 16.96, a
#: spread of 9.4 %, so at 0.01 that one circle reached the IR four times.
#:
#: 0.10 is above that spread and far below any real pair. MEASURED on
#: `143-260302-5738-NGN-HX`: of 348 co-centred pairs on page 1, 191 differ
#: by more than 35 % — concentric rings, bolt circles, a hole inside its
#: own callout ring — and every one of them survives this band. A
#: counterbore, the closest real case, is 2x apart.
DUP_RADIUS_REL = 0.10
#: Containment slack as a fraction of the outline's larger span — rounding,
#: not policy.
CONTAIN_TOL_FRAC = 0.02
#: Over-count is "far more" than the evidence only when it exceeds BOTH.
#: Two unlabelled holes are common; a hundred are not.
OVERRUN_SLACK = 4
OVERRUN_FACTOR = 2.0
#: What the prompt asks a reader for, so the cap and the ask cannot drift.
DEFAULT_BUDGET = 20
ENV_BUDGET = "FACTORY_FEATURE_CAP_MAX"

#: `5-φ9`, `2x3-φ6`, `4-M8`, `4-R3`. Every extra count only RAISES the
#: ceiling, which is the safe direction for a cap.
_COUNT_CALLOUT = re.compile(
    r"(\d+)\s*[-xX×－]\s*"
    r"(?:[øØΦφの]\s*\d*(?:\.\d+)?|M\d+(?:\.\d+)?|R\d+(?:\.\d+)?)"
)
#: A diameter on its own — one hole each. `の` is deliberately absent: alone
#: it is the most common particle in Japanese.
_PHI_VALUE = re.compile(r"[øØΦφ]\s*(\d+(?:\.\d+)?)")


def budget_default():
    """Read at call time, so a test or an operator can move it."""
    raw = (os.environ.get(ENV_BUDGET) or "").strip()
    return _BUDGET[raw.isdigit() and int(raw) > 0](raw)


_BUDGET = {True: lambda raw: int(raw), False: lambda _raw: DEFAULT_BUDGET}


def _keep_callout(seen, token, rows, count, raw):
    seen.add(token)
    rows.append((count, raw))


_SEEN = {True: lambda *_a: None, False: _keep_callout}


def expected_holes(text):
    """(count, evidence) from the sheet's own callouts."""
    body = str(text or "")
    counted = tuple(
        (int(m.group(1)), m.group(0).strip(), m.span())
        for m in _COUNT_CALLOUT.finditer(body)
        if 1 <= int(m.group(1)) <= 64
    )
    # `2-Ø6` and its own gloss `2 x Ø6` are one statement in two spellings.
    seen, rows = set(), []
    for count, raw, _span in counted:
        token = re.sub(r"\s+", "", raw).lower()
        _SEEN[token in seen](seen, token, rows, count, raw)
    spans = tuple(span for _c, _r, span in counted)
    standalone = sum(
        1 for m in _PHI_VALUE.finditer(body)
        if not any(lo <= m.start() < hi for lo, hi in spans)
    )
    return sum(count for count, _raw in rows) + standalone, tuple(raw for _c, raw in rows)


def printed_diameters(text):
    return tuple(float(m.group(1)) for m in _PHI_VALUE.finditer(str(text or "")))


# --- reading one pool entry -------------------------------------------------


def _centre(item):
    """A centre is whatever can be read as two numbers.

    `isinstance(c, (list, tuple))` was the first version and it was wrong in
    the only place that matters: `holes.measure` returns a numpy array, so
    every real hole read as "no centre" and both the duplicate rule and the
    containment rule were silently inert in the live pipeline while their
    unit tests — which pass tuples — stayed green. The `cad_ink` golden
    caught it: four fits of one ring, `dropped_duplicates: 0`."""
    try:
        c = item.get("center")
        return (float(c[0]), float(c[1]))
    except (AttributeError, TypeError, ValueError, IndexError, KeyError):
        return None


def _radius(item):
    return float(item.get("radius_px") or item.get("radius") or 0.0)


_RESID = {True: lambda v: float(v), False: lambda _v: math.inf}


def _residual(item):
    value = item.get("residual")
    return _RESID[isinstance(value, (int, float))](value)


def _agreement(item):
    return len(tuple(item.get("sources") or ()))


# --- 0. a hole cannot be wider than the stock -------------------------------


_SPAN = {
    True: lambda box: min(float(box[2]) - float(box[0]), float(box[3]) - float(box[1])),
    False: lambda _box: None,
}


def _span_of(box):
    return _SPAN[box is not None](box)


def _impossible(item, span):
    diameter = 2.0 * _radius(item)
    return diameter <= 0.0 or diameter >= span


_IMPOSSIBLE = {
    True: lambda holes, span: tuple(h for h in holes if not _impossible(h, span)),
    False: lambda holes, _span: holes,
}


def _drop_impossible(holes, span):
    return _IMPOSSIBLE[span is not None and span > 0](holes, span)


# --- 1. the same hole twice --------------------------------------------------


def _same_both(ca, cb, a, b, tol):
    near = math.hypot(ca[0] - cb[0], ca[1] - cb[1]) <= tol
    ra, rb = _radius(a), _radius(b)
    big = max(ra, rb)
    alike = {True: lambda: abs(ra - rb) / big <= DUP_RADIUS_REL,
             False: lambda: ra == rb}[big > 0]()
    return near and alike


_SAME = {True: _same_both, False: lambda *_a: False}


def _same(a, b, tol):
    ca, cb = _centre(a), _centre(b)
    return _SAME[ca is not None and cb is not None](ca, cb, a, b, tol)


def _add_hole(grid, kept, item, gx, gy):
    kept.append(item)
    grid.setdefault((gx, gy), []).append(item)


_ADD = {True: lambda *_a: None, False: _add_hole}


def _dedupe_one(grid, kept, item, centre, cell, tol):
    gx, gy = int(centre[0] // cell), int(centre[1] // cell)
    near = tuple(
        other
        for ax in (gx - 1, gx, gx + 1)
        for ay in (gy - 1, gy, gy + 1)
        for other in grid.get((ax, ay), ())
    )
    _ADD[any(_same(item, other, tol) for other in near)](grid, kept, item, gx, gy)


_DEDUPE = {True: _dedupe_one, False: lambda _g, kept, item, *_a: kept.append(item)}


def _dedupe(holes, tol):
    """Bucketed by the tolerance: a pairwise scan is quadratic, and a real
    page hands this 3398 items."""
    cell = max(tol, 1e-6)
    grid, kept = {}, []
    for item in holes:
        centre = _centre(item)
        _DEDUPE[centre is not None](grid, kept, item, centre, cell, tol)
    return tuple(kept)


# --- 2. a centre outside the part --------------------------------------------


_INSIDE = {
    True: lambda c, box, tol: (
        float(box[0]) - tol <= c[0] <= float(box[2]) + tol
        and float(box[1]) - tol <= c[1] <= float(box[3]) + tol
    ),
    False: lambda *_a: True,
}


def _inside(item, box, tol):
    centre = _centre(item)
    return _INSIDE[centre is not None](centre, box, tol)


def _box_tol(box):
    return CONTAIN_TOL_FRAC * max(float(box[2]) - float(box[0]),
                                  float(box[3]) - float(box[1]))


def _frame_wrong(holes, _inside_flags, notes):
    """Not one hole is inside, so the OUTLINE is what is wrong. Dropping
    every hole to protect a bad outline destroys the read."""
    notes.append("containment_skipped_frame_mismatch")
    return holes


_FRAME = {
    True: lambda holes, flags, _n: tuple(h for h, ok in zip(holes, flags) if ok),
    False: _frame_wrong,
}


def _contain_some(holes, box, notes):
    tol = _box_tol(box)
    flags = tuple(_inside(item, box, tol) for item in holes)
    return _FRAME[any(flags)](holes, flags, notes)


_CONTAIN = {True: _contain_some, False: lambda holes, _b, _n: holes}


def _contain(holes, box, notes):
    return _CONTAIN[box is not None and len(holes) > 0](holes, box, notes)


# --- 3. the sheet's callouts bound the count ---------------------------------


_THRESH = {
    True: lambda expected, _b: max(expected + OVERRUN_SLACK,
                                   int(math.ceil(expected * OVERRUN_FACTOR))),
    False: lambda _e, budget: budget,
}


def _threshold(expected, budget):
    return _THRESH[expected >= 1](expected, budget)


def _matches_printed(_item, printed):
    """A printed φ is in MILLIMETRES and this pool is in PIXELS, so the rank
    can only speak once a scale exists. It does not on any measured page,
    so this is honestly inert rather than quietly wrong."""
    del printed
    return False


_TOL = {True: _box_tol, False: lambda _box: 0.0}
_RANK_IN = {True: lambda item, box, tol: {True: 0, False: 1}[_inside(item, box, tol)],
            False: lambda _i, _b, _t: 1}


def _rank_key(index, item, box, printed):
    """Inside the part, then AGREED BY MORE PRODUCERS, then the tighter fit.

    The source ranked a VLM's list by emission order, because a list is all
    a VLM gives you. A CV pool carries evidence. MEASURED on the two pages
    above: 43 of 3398 fits and 40 of 3343 are agreed by more than one
    producer — 1.3 %, a sharp cut — while `residual` sits at p25 1.47,
    median 1.59, p75 1.65 and separates almost nothing. So agreement
    decides, and the residual only breaks ties deterministically."""
    tol = _TOL[box is not None](box)
    return (
        _RANK_IN[box is not None](item, box, tol),
        -_agreement(item),
        {True: 0, False: 1}[_matches_printed(item, printed)],
        _residual(item),
        index,
    )


def _clarify(before, expected, budget, kept, evidence):
    ev = ", ".join(evidence[:4]) or "no hole callout on the sheet"
    bound = {True: f"{expected}", False: f"at most {budget} (no hole callout)"}[expected >= 1]
    return {
        "code": {True: "hole_count_overrun", False: "feature_count_overrun"}[expected >= 1],
        "severity": "hard",
        "message_en": (
            f"The ink lane fitted {before} circles; the drawing supports {bound} ({ev}). "
            f"Kept the {kept} best-supported — confirm hole count and positions "
            "before generating."
        ),
        "message_ja": (
            f"インクレーンが{before}個の円を検出しましたが、図面の根拠は{bound}（{ev}）です。"
            f"根拠の強い{kept}個のみ保持しました — 生成前に穴数と位置を確認してください。"
        ),
    }


def _cut(holes, box, expected, evidence, budget, printed, report):
    keep_n = {True: expected, False: budget}[expected >= 1]
    ranked = sorted(range(len(holes)), key=lambda i: _rank_key(i, holes[i], box, printed))
    keep = sorted(ranked[:keep_n])
    report["dropped_overrun"] = len(holes) - len(keep)
    report["clarify"].append(_clarify(len(holes), expected, budget, len(keep), evidence))
    return tuple(holes[i] for i in keep)


_OVER = {True: _cut, False: lambda holes, *_a: holes}


def _overrun(holes, box, expected, evidence, budget, printed, report):
    threshold = _threshold(expected, budget)
    return _OVER[len(holes) > threshold](holes, box, expected, evidence, budget, printed, report)


# --- 4. slots and cutouts ----------------------------------------------------


def _cut_others(rows, budget, report, kind):
    report["dropped_others"] += len(rows) - budget
    report["notes"].append(f"{kind}_overrun_{len(rows)}_to_{budget}")
    return tuple(rows[:budget])


_OTHERS = {True: _cut_others, False: lambda rows, _b, _r, _k: rows}


def _bound_others(rows, budget, report, kind):
    return _OTHERS[len(rows) > budget](rows, budget, report, kind)


# --- the pass ----------------------------------------------------------------


def _empty_report():
    return {
        "applied": False, "holes_before": 0, "holes_after": 0, "expected_holes": 0,
        "evidence": (), "dropped_impossible": 0, "dropped_duplicates": 0,
        "dropped_outside": 0, "dropped_overrun": 0, "dropped_others": 0,
        "notes": [], "clarify": [],
    }


def _unchanged(holes, slots, cutouts, _f, _s, _c, report):
    return {"holes": holes, "slots": slots, "cutouts": cutouts, "report": report}


def _changed(_h, _s, _c, final, kept_slots, kept_cutouts, report):
    return {"holes": final, "slots": kept_slots, "cutouts": kept_cutouts,
            "report": {**report, "applied": True}}


_RESULT = {True: _changed, False: _unchanged}


def _pools(holes, slots, cutouts, box, ocr_text, dpi, budget):
    report = _empty_report()
    report["holes_before"] = len(holes)
    cap_n = {True: lambda: max(1, int(budget or 0)),
             False: budget_default}[budget is not None]()
    tol = max(DUP_CENTRE_TOL_MM * float(dpi or 200.0) / 25.4, 1.0)

    kept = _drop_impossible(holes, _span_of(box))
    report["dropped_impossible"] = len(holes) - len(kept)
    after_dup = _dedupe(kept, tol)
    report["dropped_duplicates"] = len(kept) - len(after_dup)
    after_box = _contain(after_dup, box, report["notes"])
    report["dropped_outside"] = len(after_dup) - len(after_box)

    expected, evidence = expected_holes(ocr_text)
    report["expected_holes"] = expected
    report["evidence"] = evidence
    final = _overrun(after_box, box, expected, evidence, cap_n,
                     printed_diameters(ocr_text), report)
    report["holes_after"] = len(final)

    kept_slots = _bound_others(slots, cap_n, report, "slots")
    kept_cutouts = _bound_others(cutouts, cap_n, report, "cutouts")

    dropped = (report["dropped_impossible"] + report["dropped_duplicates"]
               + report["dropped_outside"] + report["dropped_overrun"]
               + report["dropped_others"])
    return _RESULT[dropped > 0](holes, slots, cutouts, final, kept_slots, kept_cutouts, report)


def pools(holes=(), slots=(), cutouts=(), *, outline_bbox=None, ocr_text="",
          dpi=200.0, budget=None):
    """Return the pools bounded by the evidence, plus a ledger of what went."""
    try:
        return _pools(tuple(holes or ()), tuple(slots or ()), tuple(cutouts or ()),
                      outline_bbox, ocr_text, dpi, budget)
    except Exception:  # a cap that cannot run caps nothing, never a failure
        return {"holes": holes, "slots": slots, "cutouts": cutouts,
                "report": _empty_report()}
