"""§6.4 — a number belongs to the line it is WRITTEN ON, and to no other.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

P3 gave `spans` a producer and `px_per_mm` stopped being `None`. It was also
wrong: MEASURED on `143-260302-5738-NGN-HX`, page 1 came back **97.0 px/mm**
with `residual_pct 159.7` and page 2 **0.0371 px/mm**, which makes the part
22 metres wide. A 200 dpi sheet is 7.874 px/mm at 1:1.

The fault was never the span. `scale._one_span` takes the OCR region NEAREST
THE SPAN'S MIDPOINT, and with 293 rows on a sheet that is usually some other
number. Ported by shape from `kernel/factory_kernel/dimension_binding.py`
(497 lines, deleted in 97c28535), whose rules are drafting convention:

  * A number sits ON its line — within `TEXT_GAP` across it and INSIDE the
    span along it. JIS writes it about 3.5 mm above the line.
  * A number binds ONCE. Two lines cannot both claim it.
  * The scale is the MEDIAN ratio, with the count that agrees and the ids
    that do not. One pairing can no longer carry a page.
  * A span whose ends ARE the outline's edges names that axis, whatever the
    number — this is where `width` and `height` come from.
  * A value disagreeing with the pixels by more than `GROSS_SCALE_FACTOR` is
    not that axis's dimension; it is a callout that happened to sit there.

WHAT IT IS NOT. It measures nothing and reads nothing. `spans.py` owns the
pixels and the OCR lane owns the strings; this only decides which goes with
which.
"""
from __future__ import annotations

import re

#: How far a number's CENTRE may sit from the line it labels, ACROSS it.
#:
#: In MILLIMETRES, not as a fraction of the page. JIS puts the text about
#: 3.5 mm above the line, which is a physical distance the draughtsman
#: chose — it does not grow with the sheet. The module this is ported from
#: normalised by the page because normalised coordinates were all it had;
#: here the dpi is known. On a 500 px test page 0.035 of the page is 17 px
#: and rejected a number written 20 px above its line; on a 3425 px CAD
#: sheet it was 120 px and admitted a neighbouring row.
TEXT_GAP_MM = 8.0
#: Never tighter than this, for a thumbnail or an unknown dpi.
TEXT_GAP_MIN_PX = 6.0
#: A span is the outline's extent when both ends are within this fraction of
#: that axis's own length of the outline's edges.
SPAN_EDGE_TOL = 0.03
#: Ratios within this fraction of the median agree with it.
SCALE_AGREE = 0.04
#: A bound value disagreeing with the pixels by more than this FACTOR is not
#: a dimension of that axis. MEASURED in the source: a handwritten phi-13
#: whose phi the OCR dropped bound as a plate's HEIGHT — 13 mm against
#: 516 mm of pixels, a factor of 40. Ordinary disagreement stays a note.
GROSS_SCALE_FACTOR = 2.0

#: A dimension value, ignoring a diameter or radius prefix and a trailing
#: unit. A number that is part of a count callout (`4-φ9`) is not a length
#: and must not bind.
#:
#: THE UNIT IS NOT OPTIONAL TO ALLOW. `80 mm` is an ordinary way to write a
#: dimension and this pattern rejected it outright, so the synthetic plate in
#: `test_job.py` — whose three OCR rows are `80 mm`, `50 mm`, `t=10` — bound
#: nothing at all and the job stopped emitting a drawing.
#:
#: AND `t` IS NOT A LENGTH PREFIX. `t3.2` is a GAUGE; `wire._gauge` owns it
#: and it is never an extent. Accepting it here let a thickness bind to a
#: dimension line as that line's length.
_VALUE = re.compile(
    r"^\s*(?:[φΦ⌀Øø]|R)?\s*(\d+(?:\.\d+)?)\s*(?:mm|ｍｍ|㎜)?\s*$",
    re.I,
)


def _text(region):
    return str(region.get("normalized_text") or region.get("text") or region.get("original_text") or "")


def _value_of(region):
    """A dimension, or None. ZERO IS NOT A DIMENSION.

    A drawing can print a bare `0` -- an ordinate datum, a tolerance, a
    scrap of a longer number the engine split -- and dividing a span by it
    raised `ZeroDivisionError` inside `bind_spans`. `bind`'s own guard then
    caught it and returned an EMPTY result, so ONE such region silently
    cost the page EVERY binding it had, with nothing recorded anywhere.

    MEASURED on `complex_drawing_2`: the page's scale comes from a single
    binding, its 40 mm dimension at 58 px. With few spans that region was
    never a candidate and the page scaled fine; as soon as the span lane
    offered more lines a `0` became reachable and the page went from
    1.45 px/mm to no scale at all. The crash was always there, one span
    away."""
    found = _VALUE.match(_text(region))
    return _VAL[found is not None](found)


def _positive(found):
    value = float(found.group(1))
    return _NONZERO[value > 0.0](value)


_NONZERO = {True: lambda value: value, False: lambda _value: None}
_VAL = {True: _positive, False: lambda _f: None}


def _centre(region):
    box = region.get("bbox")
    return _CENTRE[isinstance(box, (list, tuple)) and len(box) == 4](box)


_CENTRE = {
    True: lambda box: ((float(box[0]) + float(box[2])) / 2.0, (float(box[1]) + float(box[3])) / 2.0),
    False: lambda _box: None,
}


def _axis_of(span):
    (x0, y0), (x1, y1) = span
    return _AXIS[abs(x1 - x0) >= abs(y1 - y0)]


_AXIS = {True: "x", False: "y"}


def _geometry(span):
    """(axis, lo, hi, pos, length) in page pixels."""
    (x0, y0), (x1, y1) = ((float(a), float(b)) for a, b in span)
    axis = _axis_of(span)
    along = (x0, x1) if axis == "x" else (y0, y1)
    pos = y0 if axis == "x" else x0
    return axis, min(along), max(along), pos, abs(along[1] - along[0])


def reach_px(dpi):
    return max(TEXT_GAP_MM * float(dpi or 200.0) / 25.4, TEXT_GAP_MIN_PX)


def _candidates(span, regions, taken, dpi):
    """Every unbound number written ON this line, nearest first."""
    axis, lo, hi, pos, _length = _geometry(span)
    reach = reach_px(dpi)
    rows = tuple(
        (abs(across - pos), index)
        for index, region in enumerate(regions)
        if index not in taken
        for centre in (_centre(region),)
        if centre is not None
        for along, across in ((centre[0], centre[1]) if axis == "x" else (centre[1], centre[0]),)
        if lo - 1.0 <= along <= hi + 1.0 and abs(across - pos) <= reach
        if _value_of(region) is not None
    )
    return tuple(sorted(rows))


#: A DRAWING IS DRAWN AT 1:N WITH N >= 1.
#:
#: So a page rendered at `dpi` carries at most `dpi / 25.4` pixels per
#: millimetre OF THE PART -- 7.87 at 200 dpi. A pairing that implies more
#: than that is not a dimension and its number is not measuring that line.
#:
#: MEASURED on `easy_drawing_1` page 2, which prints 72 and 54 for a plate
#: whose ink is 476 x 359 px (6.61 and 6.65 px/mm, two axes agreeing):
#:     7 mm over a 110 px line -> 15.71 px/mm
#:     7 mm over a 116 px line -> 16.57 px/mm
#:    72 mm over a 465 px line ->  6.46 px/mm   <- the real dimension line
#: The two 7s are the sheet's VERTICAL 7 mm dimensions bound to the
#: HORIZONTAL extension lines beside them. Being wrong twice, they
#: outvoted the right answer in `estimate_scale` -- support 1, outliers 2 --
#: so the page returned no measured scale at all and fell through to the
#: printed 尺度1:1.5 (5.249), which this sheet's own ink contradicts by 21 %.
#:
#: STATED LIMIT: a sheet drawn ENLARGED (2:1, 5:1 for a small part) really
#: does exceed this, and its ratios are refused here. That is deliberate --
#: an enlarged sheet states its 尺度 and `scale.read` has the lane for it --
#: and it fails SOFT: refusing a ratio removes evidence, it never invents
#: any. The slack covers render dpi that is not exactly nominal, not an
#: enlargement.
SCALE_CEILING_SLACK = 1.2


def ceiling_px_per_mm(dpi):
    return SCALE_CEILING_SLACK * float(dpi or 200.0) / 25.4


def bind_spans(spans, regions, dpi=200.0):
    """Each line takes the nearest number written on it; a number binds once."""
    taken = set()
    out = []
    for span in spans:
        found = _candidates(span, regions, taken, dpi)
        _TAKE[len(found) > 0](found, span, regions, taken, out, dpi)
    return tuple(out)


def _take(found, span, regions, taken, out, dpi):
    _gap, index = found[0]
    _axis, _lo, _hi, _pos, length = _geometry(span)
    value = _value_of(regions[index])
    # A refused pairing does not consume the number: it is still free to
    # bind to the line it actually measures.
    _POSSIBLE[length / value <= ceiling_px_per_mm(dpi)](
        {
            "span": span,
            "axis": _axis_of(span),
            "span_px": length,
            "value_mm": value,
            "region_id": regions[index].get("id"),
            "px_per_mm": length / value,
        },
        index, taken, out,
    )


def _keep_binding(row, index, taken, out):
    taken.add(index)
    out.append(row)


_POSSIBLE = {True: _keep_binding, False: lambda _row, _i, _t, _o: None}


_TAKE = {True: _take, False: lambda *_a: None}


def estimate_scale(bindings, agree=SCALE_AGREE):
    """The MEDIAN ratio, its support, and the ids that disagree.

    With two ratios that disagree there is no majority: the median is one of
    them and the other is an outlier, which is an honest description rather
    than a resolution."""
    ratios = tuple((row["px_per_mm"], row["region_id"] or "?") for row in bindings if row["px_per_mm"] > 0)
    return _SCALE[len(ratios) > 0](ratios, agree)


def _median(values):
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def _cluster_at(centre, ratios, agree):
    return tuple(row for row in ratios if abs(row[0] - centre) <= agree * centre)


def _rivals(ratios, agree, size):
    return tuple(
        group
        for group in (_cluster_at(value, ratios, agree) for value, _rid in ratios)
        if len(group) == size
    )


def _tied(centre, rivals, agree):
    """Two equally-sized groups that do not agree WITH EACH OTHER is not a
    close call — it is a page telling us it carries two scales, which a CAD
    sheet with an enlarged detail view genuinely does."""
    return any(
        abs(_median([value for value, _rid in group]) - centre) > agree * centre
        for group in rivals
    )


def _from_ratios(ratios, agree):
    """THE SCALE IS WHAT THE MOST DIMENSIONS AGREE ON.

    This took the MEDIAN and kept it only if the median's own neighbourhood
    outvoted everything else. That correctly refuses the case it was written
    for — MEASURED on `143-260302-5738-NGN-HX` page 1, three spans bound at
    781, 447 and 26.8 px/mm, where the median 447 was handed over with
    `support 1, outliers 2`, a number two thirds of the evidence
    contradicts — and it ALSO refuses a page where several real dimensions
    agree with each other while a crowd of junk spans does not.

    MEASURED on `complex_drawing_2`: 20 bound ratios, of which FIVE agree at
    about 4.85 px/mm and the rest scatter between 1.45 and 9.01. The median
    sits in the scatter, so the page returned no scale at all while holding
    five independent dimensions that agree. `complex_drawing_1` is the same
    shape at two of five.

    The largest agreeing group answers both: on 143-NGN every group has ONE
    member, so there is no agreement and the refusal stands.

    A lone ratio still stands, weak and recorded — it has nothing to be
    outvoted by. A group of one out of MANY does not: that is picking an
    arbitrary ratio from a crowd."""
    best = max((_cluster_at(value, ratios, agree) for value, _rid in ratios), key=len)
    centre = _median([value for value, _rid in best])
    inside = tuple(rid for value, rid in ratios if abs(value - centre) <= agree * centre)
    against = tuple(rid for value, rid in ratios if abs(value - centre) > agree * centre)
    agreed = bool(
        len(ratios) == 1
        or (len(inside) >= 2 and not _tied(centre, _rivals(ratios, agree, len(best)), agree))
    )
    return {
        **_AGREED[agreed](centre),
        "support": len(inside),
        "outliers": against,
        "disagreed": not agreed,
    }


_AGREED = {True: lambda median: {"px_per_mm": median}, False: lambda median: {"px_per_mm": None, "rejected_px_per_mm": median}}


_SCALE = {True: _from_ratios, False: lambda _r, _a: {"px_per_mm": None, "support": 0, "outliers": (), "disagreed": False}}


#: How far outside an edge a number may sit and still label it, in mm.
#: JIS puts an extent dimension just clear of the part; this is generous
#: because the band rule also has to cover the overlap test below.
#: How far outside an edge a number may sit and still label it, in mm.
#:
#: Widened from 14.0 because a chained stack puts the OVERALL dimension
#: outside the chain, and 14 mm (110 px at 200 dpi) reached the chain and
#: stopped. MEASURED on `easy_drawing_1` page 2, right of the 72 x 54 plate:
#:     7   at gap  79 px   (not centred on the edge)
#:     40  at gap  80 px   centred   <- what was bound
#:     7   at gap  81 px   (not centred)
#:     54  at gap 138 px   centred   <- the overall, out of reach
#: 20 mm is 157 px here, which clears 138 with margin.
BAND_MM = 20.0
#: Never tighter than this, for a thumbnail or an unknown dpi.
BAND_MIN_PX = 10.0
#: How far from either END of an edge a number must sit to be labelling it,
#: as a fraction of that edge.
#:
#: This replaces `BAND_COVER = 0.25`, which asked the NUMBER'S BOX to cover a
#: quarter of the edge it claims. A dimension number is a glyph cluster a few
#: millimetres wide and an edge is the whole part, so nothing could ever
#: qualify: MEASURED on `easy_drawing_1` page 2, the plate is 476 x 359 px
#: and `54` is written beside its right edge in a box about 26 x 22 px --
#: 6 % of a 359 px edge against a 25 % bar. The band lane therefore returned
#: NOTHING on either axis of an ordinary dimensioned plate.
#:
#: The intent was right and is kept: "a corner note touching the band is not
#: a dimension of that edge". A corner note sits at an END. So the question
#: is where the number sits ALONG the edge, not how much of it it covers --
#: and `54`'s centre is at y 1350 against an edge spanning 1171..1531, whose
#: midpoint is 1351.
BAND_END_MARGIN = 0.2


def band_px(dpi):
    return max(BAND_MM * float(dpi or 200.0) / 25.4, BAND_MIN_PX)


def _overlap(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


def _outside(lo, hi, c0, c1, reach):
    """Is this box clear of the edge pair and within `reach` of one of them?"""
    below = c0 - hi
    above = lo - c1
    gap = max(below, above)
    return _GAP[0.0 <= gap <= reach](gap)


_GAP = {True: lambda gap: gap, False: lambda _gap: None}


def _labels_the_edge(span, along, width):
    """Is this number's centre on the edge, clear of both ends?"""
    centre = (along[0] + along[1]) / 2.0
    margin = BAND_END_MARGIN * width
    return bool(span[0] + margin <= centre <= span[1] - margin)


def _band_one(axis, outline, regions, reach):
    """The nearest number sitting outside this axis's edges and covering them."""
    x0, y0, x1, y1 = outline
    span = {"x": (x0, x1), "y": (y0, y1)}[axis]
    other = {"x": (y0, y1), "y": (x0, x1)}[axis]
    width = max(span[1] - span[0], 1e-9)
    found = tuple(
        (gap, index)
        for index, region in enumerate(regions)
        for box in (region.get("bbox"),)
        if isinstance(box, (list, tuple)) and len(box) == 4
        for along, across in ((
            (float(box[0]), float(box[2])), (float(box[1]), float(box[3])),
        ) if axis == "x" else (
            (float(box[1]), float(box[3])), (float(box[0]), float(box[2])),
        ),)
        for gap in (_outside(other[0], other[1], across[0], across[1], reach),)
        if gap is not None
        if _labels_the_edge(span, along, width)
        if _value_of(region) is not None
    )
    # EVERY number that labels this edge, nearest first. The choice between
    # them belongs to `_chosen`, which can weigh a scale; truncating here
    # made "nearest" the only possible answer.
    return tuple(sorted(found))


#: A candidate whose implied scale is within this of the known one agrees
#: with it. Looser than `SCALE_AGREE` because a band number is measured to
#: the EDGE and a span to the arrow tips, and the two differ by an arrowhead.
BAND_SCALE_AGREE = 0.12


def _edge_px(axis, outline):
    x0, y0, x1, y1 = (float(v) for v in outline)
    return {"x": x1 - x0, "y": y1 - y0}[axis]


def _closest_to_scale(found, axis, outline, regions, ppm):
    """Of the numbers labelling this edge, the one that AGREES with the
    scale the other axis already resolved.

    `_band_one` returns them nearest-first, and nearest is wrong on a
    chained stack: a chain is drawn INSIDE its overall, so the nearest
    number measures a part of the edge and the outermost measures all of
    it. MEASURED on easy_drawing_1 page 2, whose width resolved to 6.458
    px/mm from a real dimension line and whose height edge is 359 px:
        40 mm -> 8.975 px/mm, 39 % from the width's scale
        54 mm -> 6.648 px/mm,  3 %
    So the two axes name one scale, and that is the test -- not "nearest",
    which takes the chain term, and not "largest", which is the sheet-wide
    guess `wire._assign` was deleted for."""
    edge = _edge_px(axis, outline)
    scored = tuple(
        (abs(edge / (value * ppm) - 1.0), gap, index)
        for gap, index in found
        for value in (_value_of(regions[index]),)
        if value and value > 0
    )
    agreeing = tuple(row for row in sorted(scored) if row[0] <= BAND_SCALE_AGREE)
    return _AGREEING[len(agreeing) > 0](agreeing, found)


_AGREEING = {
    True: lambda agreeing, _found: ((agreeing[0][1], agreeing[0][2]),),
    # Nothing agrees: keep the nearest, which is what this always did, and
    # let the axes' own disagreement be visible downstream.
    False: lambda _agreeing, found: found[:1],
}


def _chosen(found, axis, outline, regions, ppm):
    return _CHOSEN[bool(found) and bool(ppm) and ppm > 0](
        found, axis, outline, regions, ppm
    )


_CHOSEN = {
    True: _closest_to_scale,
    False: lambda found, _a, _o, _r, _p: found[:1],
}


def bind_plate_extent(outline, regions, dpi=200.0, px_per_mm=None):
    """The extent from a number written BESIDE the edge it measures.

    Most plates do not carry a drawn dimension line for the overall size:
    the number sits in the band just outside the edge, aligned with it.
    `spans` cannot see that, so without this rule an ordinary plate has no
    extent at all — which is what broke `test_job.py`.

    It is NOT the guess it replaces. `wire._assign` sorted every number on
    the sheet and took the largest two; this asks a POSITIONAL question of
    each candidate — is it outside this edge, within reach, and does it
    cover the edge — and takes the nearest one that answers yes. Nothing
    qualifies, nothing is returned. Rank `ocr_positioned`, below a measured
    dimension line and above the pixels."""
    reach = band_px(dpi)
    return {
        role: {
            "value_mm": _value_of(regions[index]),
            "region_id": regions[index].get("id"),
            "role": role,
            "gap_px": gap,
            "source": "ocr_positioned",
        }
        for axis, role in (("x", "width"), ("y", "height"))
        for gap, index in _chosen(
            _band_one(axis, outline, regions, reach), axis, outline, regions, px_per_mm
        )
    }


def _names_axis(row, outline):
    """A span whose ends ARE the outline's edges names that axis."""
    x0, y0, x1, y1 = (float(v) for v in outline)
    axis, lo, hi, _pos, _length = _geometry(row["span"])
    edges = {"x": (x0, x1, x1 - x0), "y": (y0, y1, y1 - y0)}[axis]
    tol = SPAN_EDGE_TOL * max(edges[2], 1e-9)
    return _NAMES[abs(lo - edges[0]) <= tol and abs(hi - edges[1]) <= tol](axis)


_NAMES = {True: lambda axis: {"x": "width", "y": "height"}[axis], False: lambda _axis: None}


def _axis_rows(bindings, outline):
    return {
        role: {"value_mm": row["value_mm"], "region_id": row["region_id"],
               "span_px": row["span_px"], "role": role, "source": "ink_span"}
        for row in bindings
        for role in (_names_axis(row, outline),)
        if role is not None
    }


def _gross(axis_row, px, px_per_mm):
    """Is this value impossible for the pixels it claims to measure?"""
    predicted = px / px_per_mm
    stated = axis_row["value_mm"]
    return max(predicted / stated, stated / predicted) > GROSS_SCALE_FACTOR


def _checked(axes, outline_px, px_per_mm):
    return {
        role: _KEEP[_gross(row, px, px_per_mm)](row, px, px_per_mm)
        for role, px in (("width", outline_px[0]), ("height", outline_px[1]))
        for row in (axes.get(role),)
        if row is not None and row["value_mm"] and px > 0 and px_per_mm
    }


_KEEP = {
    False: lambda row, _px, _ppm: row,
    True: lambda row, px, ppm: {**row, "value_mm": round(px / ppm, 1), "source": "cv",
                                "rejected": row["value_mm"]},
}


#: THE OUTLINE'S OWN AXES CAN NAME THE SCALE, AND THE TWO AXES CHECK EACH OTHER.
#:
#: `_BAND` already binds a number sitting beside an edge to that edge -- it
#: is how `width` and `height` get their `value_mm`. That answer reached the
#: EXTENT and never the SCALE, because `page.measure` runs `scale_read`
#: first and then hands the decided scale back to `bind` as
#: `known_px_per_mm`. So the lane that knows the part is 72 mm across could
#: not say how many pixels a millimetre is, and the page fell through to the
#: printed 尺度.
#:
#: MEASURED on `easy_drawing_1` page 2: the outline is 476 x 359 px and the
#: sheet prints 72 and 54, giving 6.611 and 6.648 px/mm -- two INDEPENDENT
#: measurements of different edges against different numbers, agreeing to
#: 0.6 %. The sheet's printed 尺度1:1.5 says 5.249, which its own ink
#: contradicts by 21 %.
#:
#: Ranked below a drawn dimension LINE (0.95), which is a length the
#: draughtsman measured, and above the printed note (0.5), which on this
#: corpus is wrong whenever the ink disagrees with it. One axis alone gets
#: far less: nothing checks it.
OUTLINE_AXES_AGREE = 0.05
BOTH_AXES_CONFIDENCE = 0.92
ONE_AXIS_CONFIDENCE = 0.6


def _axis_ppm(row, px):
    value = (row or {}).get("value_mm")
    usable = bool(value) and float(value) > 0 and bool(px) and float(px) > 0
    return _AXIS_PPM[usable](value, px)


_AXIS_PPM = {True: lambda v, px: float(px) / float(v), False: lambda _v, _px: None}


def _both_axes(found):
    lo, hi = min(found), max(found)
    return _AGREE[(hi - lo) <= OUTLINE_AXES_AGREE * hi]((lo + hi) / 2.0)


_AGREE = {
    True: lambda ppm: {"px_per_mm": ppm, "source": "outline_axes",
                       "confidence": BOTH_AXES_CONFIDENCE, "evidence": ()},
    # Two axes that do NOT agree are not one scale. Refusing here leaves the
    # other candidates to answer instead of averaging two different sheets.
    False: lambda _ppm: {"px_per_mm": None, "source": None},
}

_CANDIDATE = {
    0: lambda _found: {"px_per_mm": None, "source": None},
    1: lambda found: {"px_per_mm": found[0], "source": "outline_axis",
                      "confidence": ONE_AXIS_CONFIDENCE, "evidence": ()},
    2: _both_axes,
}


def outline_scale_candidate(bound=None, outline_px=None, *, dpi=200.0):
    """A scale candidate for `scale.read`'s `extra` pool, or an empty one.

    Physically bounded like every other ratio: a drawing is drawn at 1:N
    with N >= 1, so an outline axis implying more than `dpi / 25.4` pixels
    per millimetre is not a reading of that edge."""
    size = tuple(outline_px or ())
    found = tuple(
        ppm
        for name, index in (("width", 0), ("height", 1))
        for ppm in (_axis_ppm((bound or {}).get(name), size[index] if len(size) > index else None),)
        if ppm is not None and ppm <= ceiling_px_per_mm(dpi)
    )
    return _CANDIDATE[len(found)](found)


def bind(spans=(), regions=(), *, page_shape=None, dpi=200.0, outline=None,
         outline_px=None, known_px_per_mm=None):
    """Which number goes with which line, and the scale that follows."""
    return _BIND[page_shape is not None](spans, regions, dpi, outline, outline_px, known_px_per_mm)


def _run(spans, regions, dpi, outline, outline_px, known):
    try:
        return _bound(spans, regions, dpi, outline, outline_px, known)
    except Exception:  # a binding that cannot run binds nothing, never raises
        return _EMPTY()


def _bound(spans, regions, dpi, outline, outline_px, known):
    rows = bind_spans(tuple(spans or ()), tuple(regions or ()), dpi)
    scale = estimate_scale(rows)
    axes = _AXES[outline is not None](rows, outline)
    # A drawn dimension line outranks a number merely sitting beside the
    # edge, so the band only fills an axis the spans left empty.
    axes = {**_BAND[outline is not None](
        outline, tuple(regions or ()), dpi, known or scale["px_per_mm"]), **axes}
    ppm = known or scale["px_per_mm"]
    checked = _CHECK[outline_px is not None and ppm is not None](axes, outline_px, ppm)
    return {
        **scale,
        "source": {True: "dimension_line", False: None}[len(rows) > 0],
        "bindings": rows,
        "width": checked.get("width"),
        "height": checked.get("height"),
    }


_AXES = {True: _axis_rows, False: lambda _rows, _o: {}}
_BAND = {True: bind_plate_extent, False: lambda _o, _r, _d, _p: {}}
_CHECK = {True: _checked, False: lambda axes, _px, _ppm: axes}


def _EMPTY():
    return {"px_per_mm": None, "support": 0, "outliers": (), "disagreed": False,
            "source": None, "bindings": (), "width": None, "height": None}


_BIND = {True: _run, False: lambda *_a: _EMPTY()}
