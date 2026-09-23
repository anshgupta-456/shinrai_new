"""S5b BIND — a read number meets a measured span and the page becomes metric.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

BIND is the verb the spec never named, and its absence was the whole of §3.
The work existed, scattered across four modules that each did a quarter of
it and none of which could see the others: `wire._sized` took the two
largest numbers, `scale.py` starved for spans, `ir/features._params`
carried only measured millimetres, and `represent._link_dims` needed a role
nobody assigned.

FOUR JOBS, IN ORDER, ONCE.

① **Scale.** `geometry/binding.py` already binds a number to the span it is
   written on. What it could not do is use a number nobody drew a span for.
   MEASURED: `596-BIN` produces **zero spans** — its dimension lines are
   freehand and the morphological opening cannot see them — while S4 reads
   `9 × 30 × t2` straight off the sheet. A read value over the pixels the
   ink measured is a scale on a sheet where the span lane has nothing.

② **Millimetres.** Applied across the whole pool. This is the line
   `page.measure` was written for and never executed: it resolved a better
   scale inside `binding.bind` and then converted the holes with the OLD
   `scale_read` value, so the better answer reached the record and nothing
   else. Tenth instance of registered-and-unreachable in this tree.

③ **Roles.** `width` / `height` / `thickness` stamped on the rows that
   state them — from the reader's own statement first, from the band
   position the binding already computed second, and NEVER from "the
   largest number", which is the guess this stage exists to end.

④ **Ranked merge.** §5.2, in `bind/rank.py`. Two lanes now answer the same
   question, so for the first time there is something to rank.

WHAT THIS STAGE MAY NOT DO. It measures nothing and reads nothing: the ink
lane owns pixels, the OCR lane owns strings, S4 owns what they mean. This
only decides which of them is believed, and writes down what the others
said. An axis with no candidate stays ABSENT — never zero, never a
fallback — because the repair ladder can act on an unknown and cannot act
on a confident wrong number.
"""
from __future__ import annotations

from drawing_pipeline.bind.rank import agree, agreed, merge
from drawing_pipeline.semantic.schema import value_keys

#: The roles this stage resolves. `quantity` is a count, not a length, and
#: is left to S4; `reference` and `struck` are statements ABOUT a row.
AXES = ("width", "height", "thickness")

#: The ink lane's source name per axis. Width and height carry whatever
#: `wire._extent` stamped; a thickness only ever comes from a printed `t…`
#: token, which is an `ocr_callout` — read from the sheet, not positioned
#: against geometry.
_INK_SOURCE = {
    "width": lambda row: row.get("extent_source"),
    "height": lambda row: row.get("extent_source"),
    "thickness": lambda _row: "ocr_callout",
}

#: A scale derived from a `cv` axis is the scale it was made from. `cv` IS
#: pixels over a scale, so the round trip returns the input and calling it
#: corroboration would let one guess vote for itself twice.
_CIRCULAR = frozenset({"cv", "guess"})


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _first(values):
    listed = tuple(values or ())
    return _FIRST[len(listed) > 0](listed)


_FIRST = {True: lambda listed: listed[0], False: lambda _listed: None}


# --- ① and ④ : the candidates, and the merge -------------------------------


def _ink_rows(outlines, extent, role):
    """The ink lane's already-resolved answer for one axis, or nothing."""
    key = f"{role}_mm"
    named = _INK_SOURCE[role]
    return tuple(
        {
            "value": row.get(key),
            "source": named(row),
            "region_id": (extent.get(role) or {}).get("region_id"),
            "lane": "ink",
        }
        for row in outlines
        if _number(row.get(key)) is not None
    )[:1]


def _either(first, second):
    return _EITHER[first is not None](first, second)


_EITHER = {True: lambda first, _second: first, False: lambda _first, second: second}


def _by_role(feature, role):
    """`value_mm` counts for this axis only if the reader SAID it is this axis."""
    return _MATCHED[feature.get("role") == role](feature)


_MATCHED = {True: lambda feature: _number(feature.get("value_mm")), False: lambda _feature: None}


def _claim_thickness(feature):
    """A gauge has its own field and needs no role: `t2.0` is never an axis
    anyone dimensions. A reader that used `role: thickness` with a plain
    `value_mm` instead is saying the same thing and is accepted."""
    return _either(_number(feature.get("thickness_mm")), _by_role(feature, "thickness"))


_CLAIM = {
    "width": lambda feature: _by_role(feature, "width"),
    "height": lambda feature: _by_role(feature, "height"),
    "thickness": _claim_thickness,
}


def _read_value(feature, role):
    """What this feature states for this axis, if it states one AS A READING.

    `value_source` is not decoration. A magnitude with no declared
    provenance is a number the model produced, not one it read, and it has
    no `linked_ocr` for anyone to check it against. Those are COUNTED in
    the report rather than used — visible, and not evidence."""
    return _STAMPED[feature.get("value_source") == "read"](_CLAIM[role](feature))


_STAMPED = {True: lambda value: value, False: lambda _value: None}


def _unstamped(features, role):
    """Values that would have counted had the reader declared them read."""
    return sum(
        1
        for feature in features
        if _CLAIM[role](feature) is not None and feature.get("value_source") != "read"
    )


def _read_rows(features, role):
    return tuple(
        {
            "value": value,
            "source": "vlm",
            "region_id": _first(feature.get("linked_ocr")),
            "lane": "read",
            "feature_id": feature.get("id"),
        }
        for feature in features
        for value in (_read_value(feature, role),)
        if value is not None
    )


def _axis(outlines, extent, features, role):
    """Deterministic lane FIRST — see `rank.merge`. A tie does not move it."""
    return merge(_ink_rows(outlines, extent, role) + _read_rows(features, role))


# --- ① : the scale ----------------------------------------------------------


def _span_scale(extent):
    """The binding's median ratio, unless the spans contradicted each other."""
    value = _number(extent.get("px_per_mm"))
    return _SPAN[value is not None and extent.get("disagreed") is not True](value)


_SPAN = {
    True: lambda value: ({"value": value, "source": "ink_span", "lane": "span"},),
    False: lambda _value: (),
}


def _printed_scale(scale):
    value = _number(scale.get("px_per_mm"))
    return _PRINTED[value is not None](value, scale)


_PRINTED = {
    True: lambda value, scale: ({"value": value, "source": scale.get("source") or "ocr_callout", "lane": "printed"},),
    False: lambda _value, _scale: (),
}


def _px_of(outlines, role):
    box = _first(tuple(row.get("bbox") for row in outlines if row.get("bbox")))
    return _PX[isinstance(box, (list, tuple)) and len(box) == 4](box, role)


def _span_px(box, role):
    corners = tuple(_number(value) for value in box)
    return _CORNERS[None not in corners](corners, role)


_PX = {True: _span_px, False: lambda _box, _role: None}
_CORNERS = {
    True: lambda c, role: {"width": c[2] - c[0], "height": c[3] - c[1]}[role],
    False: lambda _c, _role: None,
}


def _handshake(outlines, axes):
    """A stated number over the pixels it measures — §5.1 at page level."""
    return tuple(
        {"value": px / row["value"], "source": row.get("source"), "lane": f"handshake_{role}"}
        for role in ("width", "height")
        for row in (axes.get(role),)
        if isinstance(row, dict) and _number(row.get("value")) not in (None, 0.0)
        if row.get("source") not in _CIRCULAR
        for px in (_px_of(outlines, role),)
        if px is not None and px > 0
    )


def _scale_of(extent, scale, outlines, axes):
    return merge(_span_scale(extent) + _printed_scale(scale) + _handshake(outlines, axes))


# --- ② : millimetres across the pool ----------------------------------------

#: Every pool row that can carry a millimetre, and how. Each entry is
#: (source key in pixels, destination key in millimetres). A pool absent
#: here keeps its pixels — which is honest — rather than gaining a field
#: some later stage would read as measured.
_POOL_MM = {
    "holes": (("radius_px", "radius_mm"), ("diameter_px", "diameter_mm")),
    "slots": (("width_px", "width_mm"), ("length_px", "length_mm")),
    "cutouts": (("width_px", "width_mm"), ("height_px", "height_mm")),
    "scallops": (("radius_px", "radius_mm"),),
}


def _diameter_px(row):
    radius = _number(row.get("radius_px"))
    return _DIA[radius is not None](radius)


_DIA = {True: lambda radius: {"diameter_px": 2.0 * radius}, False: lambda _radius: {}}


def _converted(row, pairs, ppm):
    source = {**row, **_diameter_px(row)}
    return {
        dest: round(_number(source.get(src)) / ppm, 4)
        for src, dest in pairs
        for value in (_number(source.get(src)),)
        if value is not None and source.get(dest) is None
    }


def _pool_mm(rows, pairs, ppm, counter):
    out = []
    for row in rows:
        gained = _converted(row, pairs, ppm)
        counter.append(len(gained) > 0)
        out.append({**row, **gained})
    return tuple(out)


def _apply_mm(geometry, ppm, counter):
    """Fill what has no millimetre. NEVER overwrite what does.

    A pool row that already carries `diameter_mm` was converted by
    `page.measure` under the scale that was known then. Recomputing it here
    would silently restate a measurement; this stage resolves, it does not
    re-measure."""
    return {
        **geometry,
        **{
            name: _pool_mm(tuple(geometry.get(name) or ()), pairs, ppm, counter)
            for name, pairs in _POOL_MM.items()
            if geometry.get(name)
        },
    }


_MM = {True: _apply_mm, False: lambda geometry, _ppm, _counter: geometry}


# --- ③ : roles --------------------------------------------------------------

#: A role S4 or the OCR lane already established. BIND may fill an empty
#: role; it may never overwrite `struck` or `reference`, which decide
#: whether a dimension DRIVES and were established from the page itself.
_OPEN_ROLES = frozenset({None, "", "feature"})


def _role_ids(report):
    return {
        row["region_id"]: role
        for entry in report
        for role in AXES
        for row in ((entry.get(role) or {}),)
        if row.get("region_id")
    }


def _stamp(feature, by_region):
    hits = tuple(by_region[ref] for ref in (feature.get("linked_ocr") or ()) if ref in by_region)
    return _STAMP_ROLE[len(hits) > 0 and feature.get("role") in _OPEN_ROLES](feature, hits)


_STAMP_ROLE = {
    True: lambda feature, hits: {**feature, "role": hits[0], "role_source": "bind"},
    False: lambda feature, _hits: feature,
}


def roles(features, report):
    """Stamp the axis a row was BOUND to onto the feature that cites it."""
    by_region = _role_ids(report)
    return tuple(_stamp(feature, by_region) for feature in (features or ()))


# --- the stage --------------------------------------------------------------


#: `extent_source` describes the EXTENT and nothing else. A thickness read
#: from a `t3.2` token has its own provenance, and folding it into the same
#: stamp would make `rank.rank_of` take the pair at the weakest of three —
#: downgrading a measured width because a gauge came from elsewhere.
_EXTENT_AXES = ("width", "height")


def _written(outlines, axes):
    """Only the FIRST outline is resolved.

    `_ink_rows` reads the first outline's value, so writing the answer to
    every row on the page would tell a second part it is the size of the
    first. Multi-part is out of scope for v2 and this is the shape that
    stays correct when it arrives."""
    resolved = {
        f"{role}_mm": row["value"]
        for role in AXES
        for row in ((axes.get(role) or {}),)
        if _number(row.get("value")) is not None
    }
    stamp = _SOURCE_STAMP[len(resolved) > 0](axes)
    head = tuple({**row, **resolved, **stamp} for row in outlines[:1])
    return head + tuple(outlines[1:])


def _stamp_of(axes, names, key):
    named = tuple(
        (axes[role] or {}).get("source") or "?"
        for role in names
        if isinstance(axes.get(role), dict)
    )
    return _NAMED[len(named) > 0](key, named)


_NAMED = {
    True: lambda key, named: {key: "+".join(sorted(set(named)))},
    False: lambda _key, _named: {},
}


def _sources(axes):
    return {
        **_stamp_of(axes, _EXTENT_AXES, "extent_source"),
        **_stamp_of(axes, ("thickness",), "thickness_source"),
    }


_SOURCE_STAMP = {True: _sources, False: lambda _axes: {}}


def _readings(features):
    """Declared readings on this page, INCLUDING axes BIND does not resolve.

    `pitch_mm` and `pcd_mm` are read by S4 and ranked by nobody yet. A
    count on the record is how that stays visible instead of becoming
    the eleventh thing that arrives and is quietly dropped. The field
    list comes from the schema — a second copy here is a field added
    there and forgotten."""
    keys = tuple(name for name in value_keys() if name != "value_source")
    return sum(
        1
        for feature in features
        if feature.get("value_source") == "read"
        and any(feature.get(key) is not None for key in keys)
    )


def _page(page, features):
    geometry = page.get("geometry") or {}
    outlines = tuple(geometry.get("outlines") or ())
    extent = geometry.get("extent") or {}
    mine = tuple(item for item in features if item.get("page_id") == page.get("page_id"))
    axes = {role: _axis(outlines, extent, mine, role) for role in AXES}
    scale = _scale_of(extent, geometry.get("scale") or {}, outlines, axes)
    ppm = (scale or {}).get("value")
    counter = []
    metric = _MM[ppm is not None and ppm > 0](geometry, ppm, counter)
    entry = {
        "page_id": page.get("page_id"),
        "px_per_mm": ppm,
        "scale_source": (scale or {}).get("source"),
        "scale_agreed": agreed(scale),
        "scale_conflicts": (scale or {}).get("conflicts") or (),
        "millimetres_applied": sum(1 for gained in counter if gained),
        **{role: axes[role] for role in AXES},
        "readings": _readings(mine),
        **{f"{role}_unstamped": _unstamped(mine, role) for role in AXES},
    }
    return {**page, "geometry": {**metric, "outlines": _written(outlines, axes)}}, entry


def resolve(package=None, features=(), **_k):
    """One pass. Returns the bound package, the stamped features, the record.

    ⑤ runs HERE and not in some caller that might forget. This tree has
    already logged four operators that were registered, tested and never
    reached; a cross-check nobody calls would be the fifth, and it is the
    one that catches the 97.0-px/mm page."""
    pages = tuple((package or {}).get("pages") or ())
    done = tuple(_page(page, tuple(features or ())) for page in pages)
    report = tuple(entry for _page_out, entry in done)
    return {
        "package": {**(package or {}), "pages": tuple(page_out for page_out, _entry in done)},
        "features": roles(features, report),
        "report": report,
        "defects": {"scale_disagreement": cross_check(report), "pages_agree": consistent(report)},
    }


def cross_check(report):
    """Every page whose scale had a contradicting candidate — §5.1 ⑤.

    Disagreement is a DEFECT ON THE RECORD, not a tie to be broken quietly.
    `143-260302-5738-NGN-HX` resolved 97.0 px/mm on one page and 0.0371 on
    the other — 12× too large and a part 22 metres wide — and the only
    reason anybody knows that is that the cross-check said so."""
    return tuple(
        {"page_id": entry.get("page_id"), "px_per_mm": entry.get("px_per_mm"),
         "conflicts": entry.get("scale_conflicts") or ()}
        for entry in (report or ())
        if len(entry.get("scale_conflicts") or ()) > 0
    )


def consistent(report, tolerance=None):
    """Do the pages of one document agree about scale? Total over anything."""
    values = tuple(
        value for entry in (report or ()) for value in ((entry or {}).get("px_per_mm"),)
        if _number(value) is not None
    )
    del tolerance
    return _CONSISTENT[len(values) > 1](values)


_CONSISTENT = {
    True: lambda values: all(agree(values[0], value) for value in values[1:]),
    False: lambda _values: True,
}
