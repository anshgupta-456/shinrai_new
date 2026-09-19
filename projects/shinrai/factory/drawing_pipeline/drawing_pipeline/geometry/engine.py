"""§4.3 — run every candidate through the fitter; keep the lowest residual.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Producers propose. This engine never invents a number: `fitting.fit` owns
centre, radius, and line, and a failed fit (`ok=False`) contributes nothing.
Two proposals of the same entity collapse to the lower residual. `sources`
records every producer that proposed it. `model_only` is True only when no
classical producer saw it.
"""
from __future__ import annotations

from drawing_pipeline.geometry.fitting import fit

LEARNED = frozenset({"sam", "mlsd", "symbols", "layout", "restore", "attention"})
CLASSICAL = frozenset(
    {
        "hough",
        "ransac",
        "edcircles",
        "edlines",
        "ink",
        "line-vs-arc",
        "dot_blob",
        "stroke_graph",
        "vector",
        "fld",
        "regionprops",
        "ellipse",
        "void",
        "heavy_ink",
        "contour",
        "arrow",
        "hatch",
        "slot",
        "symbol",
    }
)


def _circle_key(entity):
    c = entity["center"]
    return (
        "circle",
        round(float(c[0])),
        round(float(c[1])),
        round(float(entity["radius"])),
    )


def _line_key(entity):
    p = entity["point"]
    n = entity["normal"]
    flip = {True: 1.0, False: -1.0}[float(n[0]) > 0 or (float(n[0]) == 0.0 and float(n[1]) >= 0.0)]
    nn = n * flip
    return (
        "line",
        round(float(p[0])),
        round(float(p[1])),
        round(float(nn[0]), 2),
        round(float(nn[1]), 2),
    )


KEYS = {
    "circle": _circle_key,
    "line": _line_key,
}


def _keep_old(old, _new):
    return old


def _keep_new(_old, new):
    return new


_BETTER = {True: _keep_old, False: _keep_new}


def _sources_of(entity):
    return entity.get("sources") or ((entity["producer"],) if entity.get("producer") else ())


def _stamp(entity, sources):
    src = tuple(dict.fromkeys(sources))
    return {
        **entity,
        "sources": src,
        "model_only": bool(src) and not (set(src) & CLASSICAL) and bool(set(src) & LEARNED),
    }


def _one(candidate):
    out = fit(candidate["kind"], candidate["points"])
    return _stamp({**out, "producer": candidate.get("producer")}, _sources_of(candidate))


def _dedup(entities):
    best = {}
    for entity in entities:
        key = KEYS[entity["kind"]](entity)
        rival = best.get(key)
        winner = _BETTER[rival is not None and rival["residual"] <= entity["residual"]](rival, entity)
        best[key] = _stamp(winner, _sources_of(rival or {}) + _sources_of(entity))
    return tuple(best.values())


def measure(candidates):
    fitted = tuple(_one(c) for c in candidates)
    return _dedup(tuple(filter(lambda entity: entity["ok"], fitted)))


def tag_restored_only(original=(), restored=()):
    keys = {KEYS[entity["kind"]](entity) for entity in original if entity.get("kind") in KEYS}
    return tuple(
        {**entity, "restored_only": KEYS[entity["kind"]](entity) not in keys}
        for entity in restored
        if entity.get("kind") in KEYS
    )
