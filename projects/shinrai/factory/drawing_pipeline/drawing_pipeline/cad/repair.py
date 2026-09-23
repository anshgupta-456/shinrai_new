"""Stage 8b — fix what the judgement named, on every route, and say so.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The SKU tree's NINTH recorded instance of registered-but-unreachable was
this exact thing: `repair_unbuildable_geometry` existed and was tested, and
a joined document reached neither funnel that called it, so a multi-part IR
was "the one geometry in this pipeline that could be told exactly what was
wrong with it and never offered an operator that fixes it". In this tree it
is worse — there was no repair at all. Stage 8 judged, Stage 9 wrote the
judgement to disk.

WHY IT LIVES INSIDE STAGE 8. The nine stage names are the spec's (§5) and a
tenth is not available. `deliver` is the wrong home — it writes files, and
fixing a part must not be conditional on writing it. So `verify` becomes:
judge, repair what the judgement names, rebuild, judge again, and keep both
judgements. One funnel, every route, including a joined document.

THE RULE A LADDER NEEDS AND A SINGLE PART NEVER DOES. Every operator is
written for ONE part. Turned loose on a document of four laid out side by
side, the cheapest way to answer a complaint about part three is to stop
having part three — and the report improves. A repair that reduces the body
count is REFUSED whatever it does to the report.

JUDGED BY WHAT IT CHANGED. An operator is kept when the check it claims to
answer stops failing and no other check starts failing. Not by an averaged
score: a score cannot tell "fixed it" from "removed the thing that was
wrong with it".

WHAT IS NOT PORTED, AND WHY. `cad_j_repair.py` carries seven operators. Four
of them — `arc_to_chord`, `self_crossing_outline`, `outline_exceeds_extent`,
`perimeter_holes` — are gated on issue codes this tree's Stage 8 does not
emit (`path_geometry_invalid`, `outline_self_crossing`,
`feature_count_underfit`). Registering an operator that cannot fire is the
bug this module exists to end, so they wait for the codes. The gate is
enforced: `test_every_registered_operator_is_gated_on_a_check_this_tree_emits`.
"""
from __future__ import annotations

MAX_ROUNDS = 3
#: What a page is assumed to be at, when nothing resolved a scale: 1:1 at
#: the tree-wide render dpi (§4.1, 200, never changed). 25.4 / 200.
NOMINAL_MM_PER_PX = 25.4 / 200.0


def _features(ir):
    return tuple((ir or {}).get("features") or ())


def _outlines(ir):
    return tuple(f for f in _features(ir) if f.get("feature_type") == "outline")


def _params(feature):
    return dict(feature.get("params") or {})


def _sized(feature):
    params = _params(feature)
    return bool(params.get("width_mm")) and bool(params.get("height_mm"))


def _replace(ir, feature_id, params):
    return {
        **ir,
        "features": tuple(
            {**f, "params": params} if f.get("id") == feature_id else f
            for f in _features(ir)
        ),
    }


# --- best_estimate_extent ----------------------------------------------------


def _read_extent(package, feature_id):
    """The extent the evidence lane resolved, if it resolved one.

    `wire._sized` writes `width_mm` / `height_mm` / `extent_source` onto the
    package outline from a dimension line or from pixels over a scale. Rank
    5 and rank 4 respectively, and both outrank this module's rank-1 guess.
    """
    rows = tuple(
        row
        for page in ((package or {}).get("pages") or ())
        for row in ((page.get("geometry") or {}).get("outlines") or ())
        if row.get("id") == feature_id or feature_id is None
    )
    found = tuple(r for r in rows if r.get("width_mm") and r.get("height_mm"))
    return _READ[len(found) > 0](found)


_READ = {
    True: lambda found: {"width_mm": float(found[0]["width_mm"]),
                         "height_mm": float(found[0]["height_mm"]),
                         "extent_source": found[0].get("extent_source") or "ink_span"},
    False: lambda _f: None,
}


def _from_pixels(feature):
    """The outline's own pixels at an ASSUMED 1:1, named as an assumption.

    `Always emit CAD` is a standing rule of this project: produce a model
    and flag its defects for the human, never refuse to generate. On both
    pages of the only real CAD sheet measured, `px_per_mm` is `None` — no
    printed 尺度 token and no dimension line the span lane could find — so
    without this there is no solid at all and the operator gets nothing to
    correct.

    A size taken this way is a real answer about SHAPE and a guess about
    SCALE, and the two must not be confused: `unproven` says which."""
    box = feature.get("bbox")
    return _PIXELS[isinstance(box, (list, tuple)) and len(box) == 4](box)


def _scaled_box(box):
    width = (float(box[2]) - float(box[0])) * NOMINAL_MM_PER_PX
    height = (float(box[3]) - float(box[1])) * NOMINAL_MM_PER_PX
    return _POSITIVE[width > 0 and height > 0](width, height)


_POSITIVE = {
    True: lambda w, h: {"width_mm": round(w, 3), "height_mm": round(h, 3),
                        "extent_source": "nominal_scale", "best_estimate": True,
                        "unproven": ("scale", "width_mm", "height_mm")},
    False: lambda _w, _h: None,
}
_PIXELS = {True: _scaled_box, False: lambda _box: None}


def hole_handshake(package):
    """px_per_mm from a hole whose diameter the sheet STATES.

    MEASURED, and it is why this exists: on the `cad_ink` page the estimate
    below sized the plate from pixels at an assumed 1:1 — 4.826 mm — while
    the hole cut into it carried a READ `φ12`. A 12 mm hole in a 4.8 mm
    plate is not a best estimate, it is two different units in one solid.

    A read diameter beside its own measured pixels IS a scale — the same
    handshake `geometry/scale.py` performs for a dimension line, on the one
    piece of evidence an unscaled page still has. The MEDIAN across every
    such hole, so one bad pairing cannot carry the part.

    It reads the PACKAGE and not the IR, because the IR is the
    representation and the package is the evidence: a hole reaches Stage 6
    as `{diameter_mm}` with its pixels left behind in LOOK, while the
    package row still carries `radius_px` beside the millimetres it was
    given. Both halves of a handshake have to be in the same place."""
    ratios = tuple(
        2.0 * float(row["radius_px"]) / float(row["diameter_mm"])
        for page in ((package or {}).get("pages") or ())
        for row in (page.get("holes") or ())
        if row.get("radius_px") and row.get("diameter_mm")
        if float(row["radius_px"]) > 0 and float(row["diameter_mm"]) > 0
    )
    return _RATIOS[len(ratios) > 0](ratios)


def _median(ratios):
    ordered = sorted(ratios)
    return ordered[len(ordered) // 2]


_RATIOS = {True: _median, False: lambda _r: None}


def _from_handshake(feature, ppm):
    """`bool(...)`, not a bare `and` chain. `A and B` returns the OPERAND,
    so `... and ppm` is `None` when there is no scale and `_HAND[None]` is
    a KeyError — the same trap `cad/features.py::_box` already carries a
    paragraph about, swallowed here by `isolate()` into a silent Stage 8."""
    box = feature.get("bbox")
    usable = isinstance(box, (list, tuple)) and len(box) == 4 and ppm is not None and ppm > 0
    return _HAND[bool(usable)](box, ppm)


def _scaled_by(box, ppm):
    width = (float(box[2]) - float(box[0])) / ppm
    height = (float(box[3]) - float(box[1])) / ppm
    return _POSITIVE_HAND[width > 0 and height > 0](width, height)


_POSITIVE_HAND = {
    True: lambda w, h: {"width_mm": round(w, 3), "height_mm": round(h, 3),
                        "extent_source": "hole_handshake", "best_estimate": True,
                        "unproven": ("width_mm", "height_mm")},
    False: lambda _w, _h: None,
}
_HAND = {True: _scaled_by, False: lambda _box, _ppm: None}


def best_estimate_extent(ir, cad=None, package=None, report=None):
    """Give an unsized outline a size: the reading, then a hole that states
    its own diameter, then the pixels at an assumed 1:1."""
    del cad, report
    unsized = tuple(f for f in _outlines(ir) if not _sized(f))
    return _ESTIMATE[len(unsized) > 0](ir, unsized, package)


def _estimate_one(ir, unsized, package):
    feature = unsized[0]
    found = (
        _read_extent(package, feature.get("id"))
        or _from_handshake(feature, hole_handshake(package))
        or _from_pixels(feature)
    )
    return _FOUND[found is not None](ir, feature, found)


_ESTIMATE = {True: _estimate_one, False: lambda _ir, _u, _p: None}
_FOUND = {
    True: lambda ir, feature, found: _replace(ir, feature.get("id"), {**_params(feature), **found}),
    False: lambda _ir, _f, _found: None,
}


# --- dimension_match ---------------------------------------------------------

#: Which param a dimension's role drives. The same table `ir/represent.py`
#: uses, so a repair cannot disagree with the representation.
ROLE_PARAM = {"width": "width_mm", "height": "height_mm", "thickness": "thickness_mm"}


def dimension_match(ir, cad=None, package=None, report=None):
    """Move the geometry to the number the sheet states.

    §11.5 calls re-dimensioning the strongest check in the pipeline. When it
    fails, the sheet's printed value is rank-5 evidence and the built size
    is rank-4 at best, so the geometry moves — not the number."""
    del cad, package
    failed = frozenset(_failed_ids(report))
    rows = tuple(
        (dim, ref, ROLE_PARAM[dim["role"]])
        for dim in ((ir or {}).get("dimensions") or ())
        if dim.get("id") in failed and dim.get("role") in ROLE_PARAM
        and dim.get("value_mm") is not None
        for ref in tuple(dim.get("geometry_refs") or ())
    )
    return _MATCH[len(rows) > 0](ir, rows)


def _failed_ids(report):
    return tuple(
        item
        for row in ((report or {}).get("checks") or ())
        if row.get("name") == "redimension"
        for item in (row.get("failed") or ())
    )


def _match_rows(ir, rows):
    by_id = {f.get("id"): f for f in _features(ir)}
    patched = {
        ref: {**_params(by_id[ref]), name: float(dim["value_mm"])}
        for dim, ref, name in rows
        if ref in by_id
    }
    return _PATCHED[len(patched) > 0](ir, patched)


_MATCH = {True: _match_rows, False: lambda _ir, _rows: None}
_PATCHED = {
    True: lambda ir, patched: {
        **ir,
        "features": tuple(
            {**f, "params": patched[f.get("id")]} if f.get("id") in patched else f
            for f in _features(ir)
        ),
    },
    False: lambda _ir, _p: None,
}


# --- the ladder --------------------------------------------------------------

#: (name, operator, the checks whose failure it claims to answer). ORDER IS
#: EVIDENCE: a part with no size at all cannot be re-dimensioned, so the
#: estimate comes first — exactly as the source puts `outline_exceeds_extent`
#: before the rebuild that answers the same codes by throwing arcs away.
OPERATORS = (
    ("best_estimate_extent", best_estimate_extent, frozenset({"topology", "step_roundtrip"})),
    ("dimension_match", dimension_match, frozenset({"redimension"})),
)


def operators():
    return tuple(
        {"name": name, "answers": answers, "description": (fn.__doc__ or "").strip().split("\n")[0]}
        for name, fn, answers in OPERATORS
    )


def _body_count(ir):
    return len(_outlines(ir))


def keeps_every_body(before, after):
    """A REPAIR MAY NOT COST A BODY.

    Every operator here is written for one part. On a joined document the
    cheapest answer to a complaint about part three is to stop having part
    three, and the report improves when it does."""
    return _body_count(after) >= _body_count(before)


def _rebuild(ir, package):
    from drawing_pipeline.cad.build import build

    try:
        return build(ir, package=package)
    except Exception:  # a rebuild that cannot run leaves the CAD as it was
        return None


def _judge(cad, ir, package):
    from drawing_pipeline.cad.validate import validate

    return validate({"cad": cad or {}, "ir": ir or {}, "package": package or {}})


def answered_the_check(answered, before, after):
    """Keep a repair when the check it claimed stops failing AND no other
    check starts failing.

    NOT "the score went up". A score cannot tell "fixed it" from "removed
    the thing that was wrong with it", which is the same reasoning behind
    `keeps_every_body` and behind L-018 one layer up: a blind pass and a
    correct read are indistinguishable by score, and the blind pass scores
    better.

    A CHECK THAT WAS SKIPPED AND NOW FAILS IS NOT DAMAGE. The first
    version of this rule refused any newly-failing check, and it deadlocked
    the ladder on the commonest case there is: `best_estimate_extent` gives
    an unsized plate a size, `topology` goes green — and `redimension`,
    which had been `ok: None / no_driving_dimensions` because there was no
    solid to measure, can finally be asked and says the stated 250 mm is
    not the built 50.8. That is a question becoming ASKABLE, and refusing
    the repair for it means the second operator never gets its turn.

    So only a check that was PASSING may not break. Same sentence as
    §11.5's: a green check that measured nothing is not a weaker check, it
    is a false one — and a skipped one that turns into a real failure is
    information, not a regression."""
    gone = answered in set(before.get("errors") or ()) and answered not in set(after.get("errors") or ())
    passing = frozenset(
        row.get("name") for row in (before.get("checks") or ()) if row.get("ok") is True
    )
    broke = frozenset(after.get("errors") or ()) & passing
    return bool(gone and not broke)


def _try_one(state, name, fn, answers):
    ir, cad, package, report, log = state
    answered = tuple(a for a in (report.get("errors") or ()) if a in answers)
    return _FIRE[len(answered) > 0](state, name, fn, answered)


def _fire(state, name, fn, answered):
    ir, cad, package, report, log = state
    out = fn(ir, cad=cad, package=package, report=report)
    return _OUT[out is not None and keeps_every_body(ir, out)](state, name, out, answered)


def _accept_or_not(state, name, out, answered):
    ir, cad, package, report, log = state
    rebuilt = _rebuild(out, package)
    judged = _judge(rebuilt if rebuilt is not None else cad, out, package)
    return _KEEP[answered_the_check(answered[0], report, judged)](
        state, name, out, answered, rebuilt, judged
    )


def _keep(state, name, out, answered, rebuilt, judged):
    _ir, cad, package, _report, log = state
    log.append({"operator": name, "answered": answered[0], "changed": True,
                "errors_before": tuple(state[3].get("errors") or ()),
                "errors_after": tuple(judged.get("errors") or ())})
    return (out, rebuilt if rebuilt is not None else cad, package, judged, log)


def _reject(state, name, _out, answered, _rebuilt, judged):
    state[4].append({"operator": name, "answered": answered[0], "changed": False,
                     "refused": "did not answer the check it claimed",
                     "errors_after": tuple(judged.get("errors") or ())})
    return state


_KEEP = {True: _keep, False: _reject}
_OUT = {True: _accept_or_not, False: lambda state, *_a: state}
_FIRE = {True: _fire, False: lambda state, *_a: state}


def _round(state):
    for name, fn, answers in OPERATORS:
        moved = _try_one(state, name, fn, answers)
        if moved is not state:
            return moved
    return state


def verify_and_repair(job=None, **_k):
    """Judge, fix what the judgement named, rebuild, judge again."""
    blob = job or {}
    ir = blob.get("ir") or {}
    cad = blob.get("cad") or {}
    package = blob.get("package") or {}
    first = _judge(cad, ir, package)
    state = (ir, cad, package, first, [])
    for _attempt in range(MAX_ROUNDS):
        moved = _round(state)
        state = moved
        if moved[3].get("errors") == () or all(row.get("changed") is False for row in moved[4][-1:]):
            break
    final_ir, final_cad, _pkg, report, log = state
    return {
        "ir": final_ir,
        "cad": final_cad,
        "verify_report": {**report, "before": {"errors": tuple(first.get("errors") or ())}},
        "repairs": tuple(row for row in log if row.get("changed")),
        "repairs_refused": tuple(row for row in log if not row.get("changed")),
    }
