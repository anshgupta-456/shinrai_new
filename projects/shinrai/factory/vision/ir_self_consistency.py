"""Make a model's answer agree with itself, without inventing anything.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

MEASURED 2026-09-15 over 40 stored extractions: **29 of them reference an id they never
declared.** It is the single commonest fault in the corpus, and it comes in two shapes
that need completely different answers:

  1. A NAMING SLIP. `596-260702-3147-BIN` returned `{"target": "plate.t"}` with its only
     entity called something else, and `182-260302-NAM` did the same. The shape exists and
     the number exists; only the name is wrong. Nothing has to be invented to fix it --
     if exactly ONE declared entity could carry that attribute, the number was measured
     about that entity and no other reading is available.

  2. A FEATURE THE MODEL MEASURED AND DID NOT EMIT. `225-260702-100-KS` dimensioned
     `h1`..`h4`, wrote four `extrude/cut` ops against them, added the `hole_position`
     clarify the skill asks for -- and emitted `features: []`. That is NOT repairable
     here: the sizes are ambiguous and the centres were never stated, so anything this
     module put on the plate would be a hole nobody drew. It is reported instead, and the
     count is carried so the verifier can say how many were lost.

THE LINE BETWEEN THEM is whether the fix requires a number that was never written down.
Renaming a target requires none. Placing a hole requires a centre. So this module renames
and never places -- the same rule `perimeter_holes` follows when it refuses to place a
pattern it cannot fully resolve.
"""
from __future__ import annotations

from typing import Any

#: Attributes `resolve` can apply to a profile. `.w`/`.h` are the extents of a RECT --
#: every other entity kind hits a `continue` there -- and `.t` is the thickness of
#: whatever an extrude op builds from.
_EXTENT_ATTRS = ("w", "h")
_THICKNESS_ATTR = "t"


def _declared_ids(doc: dict[str, Any]) -> set[str]:
    out: set[str] = set()
    for key in ("entities", "features"):
        for item in doc.get(key) or []:
            if isinstance(item, dict) and item.get("id") is not None:
                out.add(str(item["id"]))
    out.discard("")
    return out


def names_a_group(root: str, known: set[str]) -> bool:
    """Whether ``root`` is the shared name of declared ids (``h2`` for ``h2_1`` .. ``h2_4``).

    MEASURED 2026-11-26 on 013-260303-4586-HT: the model declared a `4-5φ` pattern as `h2_1` .. `h2_4` and put the
    printed `5` on `h2` -- the pattern's own name. Read as an undeclared hole, it was asked for and placed as a
    fifth Ø5, in the middle of the plate's Ø25.4 bore.
    """
    root = str(root or "")
    return bool(root) and any(k.startswith(root + "_") or k.startswith(root + "-") for k in known if k != root)


def undeclared_reference_ids(doc: dict[str, Any]) -> dict[str, set[str]]:
    """Every id this answer refers to and never declared, with what referred to it.

    Reported for BOTH dimensions and ops, because the two say different things. A
    dimension naming `h1` says the reader measured it; an `extrude/cut` naming `h1` says
    the reader meant to remove material there. `225-260702-100-KS` did both.
    """
    if not isinstance(doc, dict):
        return {}
    known = _declared_ids(doc)
    refs: dict[str, set[str]] = {}
    for dim in doc.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        target = str(dim.get("target") or "").strip()
        if not target:
            continue
        # One dimension may name SEVERAL features -- a pitch between two holes arrives as
        # `h1,h2`. Each is asked about separately; the joined string names nothing.
        for part in target.split(","):
            root = part.strip().split(".", 1)[0].strip()
            if root and root not in known and not names_a_group(root, known):
                refs.setdefault(root, set()).add("dimension")
    for op in doc.get("ops") or []:
        if not isinstance(op, dict):
            continue
        profile = str(op.get("profile") or "").strip()
        if profile and profile not in known:
            refs.setdefault(profile, set()).add(f"op:{op.get('op') or op.get('kind')}")
    return refs


def _rect_ids(doc: dict[str, Any]) -> list[str]:
    return [
        str(e["id"]) for e in doc.get("entities") or []
        if isinstance(e, dict) and e.get("id") is not None
        and str(e.get("kind") or "").lower() == "rect"
    ]


def _extruded_ids(doc: dict[str, Any]) -> list[str]:
    """Profiles an extrude op actually builds from, in declaration order, deduplicated."""
    declared = _declared_ids(doc)
    out: list[str] = []
    for op in doc.get("ops") or []:
        if not isinstance(op, dict) or str(op.get("kind") or "").lower() != "extrude":
            continue
        profile = str(op.get("profile") or "").strip()
        if profile and profile in declared and profile not in out:
            out.append(profile)
    return out


def rebind_attribute_targets(doc: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Point `<undeclared>.w|.h|.t` at the one entity it can only have meant.

    ONLY WHEN THERE IS EXACTLY ONE CANDIDATE. With two rectangles on the sheet, `plate.w`
    could be either and a guess would put one part's width on another; the answer then is
    to leave it dangling and let the verifier say so. This is the same shape as the count
    guard in `perimeter_holes`: resolve it exactly, or do not touch it.

    Returns the document and a list of `old -> new` rewrites, which the caller records.
    """
    if not isinstance(doc, dict) or not doc.get("dimensions"):
        return doc, []
    known = _declared_ids(doc)
    rects = _rect_ids(doc)
    extruded = _extruded_ids(doc)
    # AN UNDECLARED ROOT THAT IS CUT, OR PLACED, IS A FEATURE -- NOT A MISSPELT OUTLINE.
    # `slot.w=40 / slot.h=12 / slot.y=30` with an `extrude/cut` on `slot` is a window the
    # model measured and never declared; renaming it `plate.w/plate.h` put the window's
    # size on the plate's ballot and silenced the one hard gate for exactly this shape,
    # `dimension_target_missing` (audit 2026-09-24, D6). The measured slips (596-BIN,
    # 182-NAM) were `.t` on the only profile and carried neither sign.
    cut_roots = {
        str(op.get("profile") or "").strip()
        for op in doc.get("ops") or []
        if isinstance(op, dict) and str(op.get("op") or "add").lower() == "cut"
    }
    placed_roots = set()
    for d in doc.get("dimensions") or []:
        if not isinstance(d, dict):
            continue
        t = str(d.get("target") or "").strip()
        if "." in t:
            r, a = t.split(".", 1)
            if a.strip().lower() in ("x", "y", "cx", "cy", "center", "center.x", "center.y"):
                placed_roots.add(r.strip())
    rewrites: list[str] = []
    for dim in doc.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        target = str(dim.get("target") or "").strip()
        if "." not in target or "," in target:
            continue
        root, attr = target.split(".", 1)
        root, attr = root.strip(), attr.strip().lower()
        if not root or root in known:
            continue
        if attr in _EXTENT_ATTRS:
            if root in cut_roots or root in placed_roots:
                continue
            candidates = rects
        elif attr == _THICKNESS_ATTR:
            # Thickness belongs to whatever is being extruded. Falling back to the rects
            # keeps `plate.t` working on an answer that declared no ops at all.
            candidates = extruded or rects
        else:
            continue
        if len(candidates) != 1:
            continue
        dim["target"] = f"{candidates[0]}.{attr}"
        rewrites.append(f"{target} -> {dim['target']}")
    return doc, rewrites


_CENTRE_ATTRS = {"x": ("center.x", "centre.x", "cx", "x"), "y": ("center.y", "centre.y", "cy", "y")}
#: Attributes that name a hole's SIZE, however the dimension is typed.
SIZE_ATTRS = frozenset({"diameter", "dia", "d", "radius", "r"})
#: Attributes of a rectangle that are its geometry: a parked number must not take one of these names.
_RECT_OWN = frozenset({"w", "h", "t", "width", "height", "thickness", "x", "y", "cx", "cy", "corner", "center",
                       "r", "radius"})


def _sized_ids(doc: dict[str, Any]) -> set[str]:
    """Ids the answer gave a size: a diameter/radius dimension, a size attribute, or a declared size."""
    out: set[str] = set()
    for dim in doc.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        target = str(dim.get("target") or "").strip()
        root, _, attr = target.partition(".")
        if str(dim.get("type") or "").lower() in ("diameter", "radius") or attr.strip().lower() in SIZE_ATTRS:
            out.add(root.strip())
    for f in doc.get("features") or []:
        if isinstance(f, dict) and (f.get("diameter") or f.get("radius")):
            out.add(str(f.get("id") or ""))
    out.discard("")
    return out


def park_shared_centres(doc: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """One centre given to two holes is where neither is: park it on the plate as the spacing it is.

    MEASURED 2026-11-27 on 013-260303-4586-HT (the .206 box): `90 -> h1.center.x`, `56 -> h1.center.y` and the same
    `90 -> h2.center.x`, `56 -> h2.center.y`, with `h2` sized nowhere. Two holes cannot share a centre; the drawing
    prints 90 and 56 as the spacing of its `4-5φ` group. On the .53 box the same model had written them on
    `plate.d1` / `plate.d2`, where `reconcile_grid_pitches` reads a parked spacing -- so this writes them there too:
    once, on the one rectangle, the other copies parked as `*_superseded` (they name nothing).

    Only when: exactly one rectangle; the pair is given whole (one x and one y) to two or more ids; and at least one of
    those ids has no size anywhere in the answer -- two SIZED ids at one centre are a stepped bore, which is real.
    Never places anything; a pair that fits none of this is left as the model wrote it.
    """
    if not isinstance(doc, dict) or not doc.get("dimensions"):
        return doc, []
    rects = _rect_ids(doc)
    if len(rects) != 1:
        return doc, []
    plate = rects[0]
    sized = _sized_ids(doc)
    entities = {str(e.get("id")) for e in doc.get("entities") or [] if isinstance(e, dict)}
    coords: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for dim in doc.get("dimensions") or []:
        if not isinstance(dim, dict) or str(dim.get("type") or "linear").lower() != "linear":
            continue
        target = str(dim.get("target") or "").strip()
        root, _, attr = target.partition(".")
        root, attr = root.strip(), attr.strip().lower()
        if not root or root in entities or "," in target:
            continue
        for axis, names in _CENTRE_ATTRS.items():
            if attr in names:
                coords.setdefault(root, {"x": [], "y": []})[axis].append(dim)
    pairs: dict[tuple[float, float], list[str]] = {}
    for root, axes in coords.items():
        if len(axes["x"]) != 1 or len(axes["y"]) != 1:
            continue
        try:
            key = (round(float(axes["x"][0]["value"]), 1), round(float(axes["y"][0]["value"]), 1))
        except (TypeError, ValueError):
            continue
        pairs.setdefault(key, []).append(root)
    shared = [(key, roots) for key, roots in pairs.items() if len(roots) >= 2 and any(r not in sized for r in roots)]
    if len(shared) != 1:
        return doc, []                       # none, or several spacings and no way to tell them apart
    (vx, vy), roots = shared[0]
    out = dict(doc)
    out["dimensions"] = [dict(d) if isinstance(d, dict) else d for d in doc["dimensions"]]
    by_id = {id(d): i for i, d in enumerate(doc["dimensions"])}
    taken = {str(d.get("id") or "") for d in out["dimensions"] if isinstance(d, dict)}
    for k, root in enumerate(roots):
        for axis in ("x", "y"):
            new = out["dimensions"][by_id[id(coords[root][axis][0])]]
            if k == 0:
                name = str(new.get("id") or "")
                if not name or name.lower() in _RECT_OWN:
                    name = "spacing_" + axis
                new["target"] = f"{plate}.{name}"
            else:
                new["target"] = ""
                sid = f"{new.get('id') or 'dim'}_superseded"
                while sid in taken:
                    sid += "_"
                new["id"] = sid
                taken.add(sid)
    return out, [f"{vx:g}, {vy:g} given as the centre of {', '.join(roots)} -> {plate} spacings"]


def repair_self_consistency(doc: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Rename what can only mean one thing; report the rest. Never place anything.

    The report is the point of the second half: an undeclared id that survives is a
    feature the reader saw and did not model, which is evidence the verifier already
    knows how to use and which used to be thrown away with the dimension.
    """
    if not isinstance(doc, dict):
        return doc, {}
    doc, parked = park_shared_centres(doc)
    doc, rewrites = rebind_attribute_targets(doc)
    remaining = undeclared_reference_ids(doc)
    notes: dict[str, Any] = {}
    if parked:
        notes["centre_pair_read_as_spacing"] = parked
    if rewrites:
        notes["rebound_targets"] = rewrites
    if remaining:
        notes["undeclared_refs"] = sorted(remaining)
        notes["undeclared_ref_count"] = len(remaining)
    return doc, notes
