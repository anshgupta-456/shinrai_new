"""Where are the holes you measured and did not draw? One small question, back.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

MEASURED 2026-09-15 on `225-260702-100-KS`. The model returned a 270 x 240 plate, four
`extrude/cut` ops against profiles `h1`..`h4`, five dimensions measuring those profiles
(including `radius 9 -> h1`), the `hole_position` clarify the skill asks for -- and
``features: []``. It found the holes, it measured them, it said it was cutting them, and
it never declared one. The part shipped as an unbroken plate.

Across 40 stored extractions **29 reference an id they never declared**.
`ir_self_consistency` answers the half that is a NAMING slip, where exactly one candidate
exists and nothing has to be invented. This module answers the other half, and it cannot
do it deterministically: the centres were never written down anywhere -- not in the OCR,
not in the ink (`detect_circles` returns `raw_count: 0` on that fax), not in the model's
own answer. There is nothing to compute from.

So it ASKS, and the question is deliberately tiny -- the rule `page_extents` proved and
`page_triage` reuses: "asked for a graph the model has many ways to produce something the
schema rejects; asked for two numbers it answers two numbers." Here it is asked for a
centre and a diameter, for ids it has already committed to, on an image it has already
read.

WHAT GUARDS IT, because a located hole is a cut in someone's steel:
  * only ids the answer ITSELF referenced -- this can never introduce a new feature;
  * a diameter must be positive, and where the model already stated one (a `radius` or
    `diameter` dimension) that number WINS -- the re-ask locates, it does not re-size;
  * a centre must fall strictly inside the declared outline;
  * per feature, not all-or-nothing. Unlike a perimeter pattern, where a partial ring is
    meaningless, each of these is an independent measurement the model made separately,
    so three located holes and an honest `feature_count_underfit` for the fourth is a
    better part than an unbroken plate.

FAIL-SOFT. Every failure is an empty list and the answer is used exactly as it arrived.
`FACTORY_LOCATE_UNDECLARED=0` turns it off.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ir_self_consistency import SIZE_ATTRS, undeclared_reference_ids

#: Asked for flat numbers, not a nested `center: [x, y]`. Same reasoning as the rest of
#: the question: the fewer shapes a strict schema has to police, the fewer answers get
#: rejected for their brackets rather than their content.
#:
#: `count` is the number PRINTED in the id's callout (`4-5φ` -> 4). MEASURED 2026-11-27 on 013-260303-4586-HT (.206):
#: one id, `h3`, stood for the four Ø5 holes, and a question that could bring back one centre per id could never
#: bring back the group. A group is taken only when the entries given for it number exactly what is printed.
_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["features"],
    "properties": {
        "features": {
            "type": "array",
            "maxItems": 24,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["id", "center_x", "center_y", "diameter", "count"],
                "properties": {
                    "id": {"type": "string"},
                    "center_x": {"type": "number"},
                    "center_y": {"type": "number"},
                    "diameter": {"type": "number"},
                    "count": {"type": "integer"},
                },
            },
        },
    },
}

TIMEOUT_S = float(os.environ.get("FACTORY_LOCATE_UNDECLARED_TIMEOUT", "120"))

#: More than this and the answer was not a few dropped features, it was a different
#: reading of the sheet -- re-sampling the whole extraction is the honest response to that.
MAX_IDS = int(os.environ.get("FACTORY_LOCATE_UNDECLARED_MAX", "12"))


def locate_enabled() -> bool:
    return os.environ.get("FACTORY_LOCATE_UNDECLARED", "1").strip().lower() not in (
        "0", "off", "false",
    )


def outline_size(doc: dict[str, Any]) -> tuple[float, float] | None:
    """The declared part's size, which every centre has to fall inside.

    MEASURED 2026-09-15 on 7098-TN, and it was a hole in this guard rather than in the
    drawing: that part's outline is a `path`, not a `rect`, so this returned ``None``,
    `accept` skipped the bounds check entirely, and the re-ask put a hole off the plate
    (`holes_off_plate`). A guard that silently does not apply is worse than no guard --
    so a path is MEASURED here rather than ignored, and anything whose extent cannot be
    established at all makes `accept` refuse instead of waving features through.
    """
    for ent in doc.get("entities") or []:
        if not isinstance(ent, dict):
            continue
        kind = str(ent.get("kind") or "").lower()
        if kind == "rect":
            try:
                width = float(ent.get("width") or 0)
                height = float(ent.get("height") or 0)
            except (TypeError, ValueError):
                continue
            if width > 0 and height > 0:
                return width, height
        elif kind in ("path", "polygon"):
            xs, ys = [], []
            start = ent.get("start")
            if isinstance(start, (list, tuple)) and len(start) >= 2:
                xs.append(float(start[0])); ys.append(float(start[1]))
            for seg in (ent.get("segments") or []) + (ent.get("points") or []):
                to = seg.get("to") if isinstance(seg, dict) else seg
                if isinstance(to, (list, tuple)) and len(to) >= 2:
                    try:
                        xs.append(float(to[0])); ys.append(float(to[1]))
                    except (TypeError, ValueError):
                        continue
            if xs and ys and max(xs) > 0 and max(ys) > 0:
                return max(xs), max(ys)
    return None


def stated_diameter(doc: dict[str, Any], fid: str) -> float | None:
    """The size the model already gave this id, if it gave one.

    A `radius` dimension is half of it. This is the number the re-ask may NOT overrule:
    it was read off the drawing in the first pass, and the second question is about
    position.
    """
    best: float | None = None
    for dim in doc.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        target = str(dim.get("target") or "").strip()
        if target.split(".", 1)[0].strip() != fid:
            continue
        kind = _size_kind(dim)
        try:
            value = float(dim.get("value"))
        except (TypeError, ValueError):
            continue
        if value <= 0:
            continue
        if kind == "radius":
            best = value * 2.0
        elif kind == "diameter" and best is None:
            best = value
    return best


def _size_kind(dim: dict[str, Any]) -> str | None:
    """`diameter` / `radius` when this dimension sizes a bore -- by its type, or by the attribute it names.

    MEASURED 2026-11-27 on 013-260303-4586-HT (.206): `{"type": "diameter", "target": "h1.diameter"}`. A size is a
    size however it is written: `h7.radius` typed `linear` is still half a bore.
    """
    kind = str(dim.get("type") or "").lower()
    if kind in ("diameter", "radius"):
        return kind
    attr = str(dim.get("target") or "").strip().partition(".")[2].strip().lower()
    if attr in SIZE_ATTRS:
        return "radius" if attr in ("radius", "r") else "diameter"
    return None


def _described_as_a_shape(doc: dict[str, Any], fid: str) -> bool:
    """Whether every dimension naming this id describes EXTENTS rather than a bore.

    MEASURED 2026-09-15 on 590-260625-9253-MH: the model referenced `slot` with
    `slot.w = 40`, `slot.h = 12` and `slot.y = 30` -- a 40 x 12 SLOT -- and this module
    turned it into a round Ø12 hole. A `.w`/`.h` pair is a rectangle's extents; nothing
    about it says circle. An id described only that way is a shape the reader named, not
    a bore it measured, and it must not be offered to a question about holes.

    A SIZE is not an extent. MEASURED 2026-11-27 on 013-260303-4586-HT (.206): `h1.diameter = 25.4` and
    `h3.diameter = 5` are attributes too, and counting them as a shape's kept the bore and the `4-5φ` group out of
    the question -- the part shipped three Ø5 stand-ins on a midline.
    """
    attrs, bare = 0, 0
    for dim in doc.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        target = str(dim.get("target") or "").strip()
        if target.split(".", 1)[0].strip() != fid:
            continue
        if _size_kind(dim):
            return False
        if "." in target:
            attrs += 1
        else:
            bare += 1
    return attrs > 0 and bare == 0


def askable_ids(doc: dict[str, Any]) -> list[str]:
    """Ids worth asking about: referenced, undeclared, a bore rather than a shape, and
    not absurdly many."""
    refs = undeclared_reference_ids(doc)
    if not refs or len(refs) > MAX_IDS:
        return []
    return sorted(f for f in refs if not _described_as_a_shape(doc, f))


def build_prompt(doc: dict[str, Any], ids: list[str]) -> str:
    lines = []
    for fid in ids:
        dia = stated_diameter(doc, fid)
        said = " (you measured it as ø{0:g})".format(dia) if dia else ""
        lines.append("  " + fid + said)
    size = outline_size(doc)
    extent = ""
    if size is not None:
        extent = (
            "The part is {0:g} wide and {1:g} tall, with its origin at the bottom-left "
            "corner. ".format(size[0], size[1])
        )
    return (
        "You already read this drawing and referred to these features, but did not give "
        "their positions:\n" + "\n".join(lines) + "\n\n"
        + extent +
        "For EACH id above, give center_x and center_y in millimetres from that origin, "
        "and the diameter in millimetres.\n\n"
        # MEASURED 2026-11-27 on HT's crop (.206), twice each: asked to "set count to the number printed", the
        # model listed the four Ø5 entries and wrote count 1 on each; worded as below it wrote 4 on all four.
        "count is how many holes that id's callout prints: 4-5φ (or 4-Ø5) prints 4, a plain 25.4φ prints 1. "
        "Write that same count on every entry of the id. When count is more than 1, give one entry for EACH "
        "of those holes, all with that same id.\n\n"
        "Read the positions off the drawing. If a feature is not visible on this page, "
        "LEAVE IT OUT -- an omitted feature is corrected later, an invented position is "
        "cut into metal. Do not add ids that are not listed above."
    )


def accept(
    doc: dict[str, Any], ids: list[str], answer: dict[str, Any] | None
) -> list[dict[str, Any]]:
    """Turn an answer into hole features, keeping only what survives every guard."""
    if not answer or not isinstance(answer, dict):
        return []
    size = outline_size(doc)
    wanted = set(ids)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    items = answer.get("features") or []
    if not isinstance(items, list):
        return []
    groups = _groups(doc, wanted, items, size)
    # An id any entry calls a group is a group: if its entries did not add up, none of it is taken.
    claimed = {str(i.get("id") or "").strip() for i in items if isinstance(i, dict) and _count(i) > 1}
    for item in items:
        if not isinstance(item, dict):
            continue
        fid = str(item.get("id") or "").strip()
        if fid not in wanted or fid in seen:
            continue                      # never introduces an id, never duplicates one
        if fid in groups:
            seen.add(fid)
            out.extend(groups[fid])
            continue
        if fid in claimed:
            seen.add(fid)
            continue
        try:
            cx = float(item["center_x"])
            cy = float(item["center_y"])
            dia = float(item["diameter"])
        except (KeyError, TypeError, ValueError):
            continue
        # THE FIRST PASS MUST HAVE CALLED IT ROUND.
        #
        # MEASURED 2026-09-15, and this module did net harm without it: on 7098-TN the
        # model dimensioned `h1`..`h8` with LINEAR values only -- never a radius, never a
        # diameter -- so nothing had said those were circles, and asking produced a hole
        # off the plate (`holes_off_plate`, 0.65 -> 0.0). On 225-260702-100-KS the one id
        # carrying `radius 9` was real and became a correct Ø18 hole.
        #
        # So the re-ask may supply a POSITION for something already read as round, and may
        # not decide that something is round. A linear dimension on an id is ambiguous --
        # it could be a pitch, an offset or a length -- and ambiguity is not evidence.
        stated = stated_diameter(doc, fid)
        if not stated:
            continue
        dia = stated                      # the first pass read it off the drawing
        if size is None:
            continue                      # no extent to check against: refuse, never wave through
        width, height = size
        if not (0.0 < cx < width and 0.0 < cy < height):
            continue                      # a centre off the part is not a centre
        if dia >= min(width, height):
            continue                      # a hole cannot exceed what it is cut in
        seen.add(fid)
        out.append({
            "kind": "hole", "id": fid, "center": [cx, cy], "diameter": dia,
            "source": "vlm", "status": "proposed",
        })
    return out


def _count(item: dict[str, Any]) -> int:
    try:
        return max(1, int(item.get("count") or 1))
    except (TypeError, ValueError):
        return 1


def _groups(
    doc: dict[str, Any], wanted: set[str], items: list[Any], size: tuple[float, float] | None
) -> dict[str, list[dict[str, Any]]]:
    """Ids the answer gave as a printed group, each as its holes -- all of a group or none of it.

    THE PRINTED COUNT IS THE GUARD (the rule `perimeter_holes` follows): a group is taken only when every entry for
    the id states the same count, there are exactly that many, each is inside the part, no two are closer than one
    diameter, and the first pass sized the id. The holes are named `<id>_1` .. `<id>_n`, the convention
    `names_a_group` reads (`h3.diameter` then names the group, not a missing hole); a name already taken refuses it.
    """
    by_id: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        if isinstance(item, dict) and str(item.get("id") or "").strip() in wanted:
            by_id.setdefault(str(item.get("id")).strip(), []).append(item)
    declared = {str(x.get("id")) for key in ("entities", "features") for x in doc.get(key) or []
                if isinstance(x, dict)}
    out: dict[str, list[dict[str, Any]]] = {}
    for fid, entries in by_id.items():
        counts = {_count(e) for e in entries}
        if len(counts) != 1 or (n := counts.pop()) < 2 or len(entries) != n or size is None:
            continue
        dia = stated_diameter(doc, fid)
        width, height = size
        if not dia or dia >= min(width, height):
            continue
        try:
            centres = [(float(e["center_x"]), float(e["center_y"])) for e in entries]
        except (KeyError, TypeError, ValueError):
            continue
        if not all(0.0 < x < width and 0.0 < y < height for x, y in centres):
            continue
        if any(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 < dia
               for i, a in enumerate(centres) for b in centres[i + 1:]):
            continue
        names = [f"{fid}_{k}" for k in range(1, n + 1)]
        if declared & set(names):
            continue
        out[fid] = [{"kind": "hole", "id": name, "center": [x, y], "diameter": dia, "source": "vlm",
                     "status": "proposed"} for name, (x, y) in zip(names, centres)]
    return out


def apply_located(
    doc: dict[str, Any], located: list[dict[str, Any]]
) -> dict[str, Any]:
    """Add the located features, and record that they came from the second question."""
    if not located:
        return doc
    features = doc.get("features")
    if not isinstance(features, list):
        features = []
    doc["features"] = features + list(located)
    meta = doc.setdefault("metadata", {})
    if isinstance(meta, dict):
        meta["located_undeclared"] = [str(f.get("id")) for f in located]
    return doc


async def locate_undeclared_features(
    doc: dict[str, Any], png: Path | None
) -> list[dict[str, Any]]:
    """Ask once for the positions of features this answer referenced and never declared."""
    if not locate_enabled() or png is None:
        return []
    ids = askable_ids(doc)
    if not ids:
        return []
    try:
        import httpx

        from extract_sketch_qwen9b import DEFAULT_QWEN9B_MODEL, DEFAULT_QWEN9B_URL
        from page_triage import _b64

        base = (DEFAULT_QWEN9B_URL or "").rstrip("/")
        if not base:
            return []
        img = _b64(Path(png))
        if img is None:
            return []
        body = {
            "model": DEFAULT_QWEN9B_MODEL,
            "temperature": 0.0,
            "max_tokens": 700,
            "messages": [{"role": "user", "content": [
                {"type": "image_url",
                 "image_url": {"url": "data:image/png;base64," + img}},
                {"type": "text", "text": build_prompt(doc, ids)},
            ]}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "locate", "strict": True, "schema": _SCHEMA},
            },
        }
        api = base if base.endswith("/v1") else base + "/v1"
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            resp = await client.post(api + "/chat/completions", json=body)
            if resp.status_code >= 400:
                return []
            msg = ((resp.json().get("choices") or [{}])[0] or {}).get("message") or {}
            text = str(msg.get("content") or "").strip()
        return accept(doc, ids, json.loads(text) if text else None)
    except Exception:  # noqa: BLE001 -- a second question is a help, never a gate
        return []
