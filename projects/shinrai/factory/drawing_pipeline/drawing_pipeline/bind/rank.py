"""§5.2 — the evidence ladder, and what happens when two lanes disagree.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Until now the rank existed only as prose in the plan and as `extent_source`
strings stamped by whichever module happened to write a field. Nothing
compared two lanes, because until S4 could report a read value there was
never more than one candidate for anything.

    operator 6 › ocr_callout = vlm = ink_span 5 › ocr_positioned = cv 4 ›
    constraint_graph 3 › guess 1

TWO RULES CARRY THIS MODULE.

**A tie does not move the field.** `vlm` sits level with `ink_span`, not
above it, so a model that read `30` cannot displace a span measured at 29.8
— `sorted` is stable and the caller lists the deterministic lane FIRST, so
an equal-rank newcomer loses. That ordering is load-bearing, not incidental:
it is the difference between the reader FILLING a field nothing else could
supply and the reader OVERWRITING a measurement. The first is the whole
point of S4; the second is how a lane that scores IoU≈0 on positions gets
to decide a dimension.

**Disagreement is recorded, never resolved by silence.** Every candidate
that loses and disagrees beyond tolerance is kept in `conflicts` with its
own value, source and rank. A field that had two answers must not read,
downstream, like a field that had one.
"""
from __future__ import annotations

RANK = {
    "operator": 6,
    "ocr_callout": 5,
    "vlm": 5,
    "ink_span": 5,
    "ocr_positioned": 4,
    "cv": 4,
    "constraint_graph": 3,
    "guess": 1,
}

#: An unnamed source ranks BELOW `guess`. It is not an error — a lane may
#: legitimately not know what it is — but it may never outrank a lane that
#: declared itself, and it is visible in the record as rank 0.
UNRANKED = 0

#: Two readings of the same quantity agree within this — relative, with an
#: absolute floor so that a 3.2 mm gauge and a 3.0 mm one are not called
#: agreement merely for being small numbers.
AGREE_REL = 0.01
AGREE_MM = 0.05


def _parts(source):
    return tuple(part for part in str(source or "").split("+") if part)


def _weakest(parts):
    """A joined stamp is only as good as its worse half.

    `wire._measured` writes `ink_span+ocr_positioned` when the two axes
    came from different lanes. Ranking that at the stronger of the two
    would let a number merely sitting beside an edge inherit the authority
    of a measured dimension line on the other axis."""
    return min(RANK.get(part, UNRANKED) for part in parts)


_RANK_OF = {True: _weakest, False: lambda _parts: UNRANKED}


def rank_of(source):
    """Total over every input, including None and an unknown name."""
    parts = _parts(source)
    return _RANK_OF[len(parts) > 0](parts)


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def agree(a, b):
    """Total. Anything unreadable as a number does not agree with anything."""
    left, right = _number(a), _number(b)
    return _AGREE[left is not None and right is not None](left, right)


def _within(left, right):
    return abs(left - right) <= max(AGREE_MM, AGREE_REL * max(abs(left), abs(right)))


_AGREE = {True: _within, False: lambda _l, _r: False}


def _ranked(row):
    return {**row, "value": _number(row.get("value")), "rank": rank_of(row.get("source"))}


def merge(candidates):
    """The highest-ranked reading, and every reading that disagreed with it.

    Returns `None` when nothing offered a number — which is an answer. A
    field with no candidate must stay absent so the repair ladder can see
    it; a zero or a fallback here is how an unknown becomes a silent wrong
    number in the solid."""
    rows = tuple(_ranked(row) for row in (candidates or ()) if _number(row.get("value")) is not None)
    return _MERGE[len(rows) > 0](rows)


def _decide(rows):
    # STABLE sort: within one rank the caller's order stands, and the
    # caller lists the deterministic lane first. See the module docstring.
    ordered = sorted(rows, key=lambda row: -row["rank"])
    winner = ordered[0]
    losers = ordered[1:]
    return {
        **winner,
        "considered": len(ordered),
        "conflicts": tuple(
            {"value": row["value"], "source": row.get("source"), "rank": row["rank"]}
            for row in losers
            if not agree(row["value"], winner["value"])
        ),
    }


_MERGE = {True: _decide, False: lambda _rows: None}


def agreed(resolved):
    """Total. Absent is not agreement — it is absence."""
    return _AGREED[isinstance(resolved, dict)](resolved)


_AGREED = {True: lambda row: len(row.get("conflicts") or ()) == 0, False: lambda _row: False}
