"""A grammar for the model's answer, so the JSON closes and the arrays end.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. Measured on the vision lane (STL-RESCORE-2026-09-04): ``response_format:
{"type":"json_object"}`` enforces NOTHING on this llama.cpp build — the model is merely
asked for JSON. At temperature 0.1 it usually complies; when it does not, a correct
reading dies on one bracket (``]`` for ``}`` at byte 137, identically on three seeds), on
unquoted keys, or on an array it cannot stop appending to (152 holes, 24 576 tokens, the
JSON never closed). ``json_repair`` catches the first two after the fact. Nothing catches
the third, and the prompt's "AT MOST 20 features" is a request the model may decline.

WHAT THIS IS. A JSON Schema for exactly the document the extraction prompt teaches
(``skills/cad_extraction.md``), sent as ``response_format: {"type": "json_schema", ...}``.
llama.cpp compiles that to a GBNF grammar and SAMPLES under it: a bracket cannot mismatch,
a key cannot go unquoted, and ``maxItems`` ends an array by construction — the model is
not asked to stop, it is unable to continue. The budgets are the same numbers the prompt
states, read from the same environment, so the ask and the cap cannot drift apart.

WHAT IT IS NOT. A grammar constrains SHAPE, never content: every number is still the
model's reading and still belongs to OCR under the TRUST law (invariant #2). It also
cannot say which twenty of a runaway are real — ``factory_kernel.feature_cap`` does that
from the sheet's own callouts, after the parse.

THE SUBSET. Only keywords llama.cpp's ``json_schema_to_grammar`` turns into GBNF:
``type`` (single or a list), ``enum``, ``properties`` + ``required`` +
``additionalProperties``, ``items`` + ``minItems`` + ``maxItems``. No ``$ref``, no
``oneOf``, no ``pattern``, no ``minimum``. ``additionalProperties`` is stated on EVERY
object because llama.cpp defaults it to false and JSON Schema defaults it to true, and a
schema that means two things is a schema that is wrong somewhere. Property ORDER is part
of the grammar (llama.cpp emits declared order), so each object lists its keys in the
order the prompt's own examples write them.

IF THE SERVER REFUSES IT. The Spark gateway is ``extra="forbid"`` and some builds reject a
schema they cannot compile. Both come back as 400/422 naming the field; the lane then
downgrades ONCE to the old ``json_object`` ask and re-sends the SAME attempt — a rejection
is not a sample and must not spend one. Whether the grammar was in force is recorded per
attempt (``violations`` against the parsed answer), so "the server ignored it" is a fact in
the trace and not a guess from a bracket bug that came back.
"""
from __future__ import annotations

import os
from typing import Any

from factory_kernel.switches import switch

SCHEMA_NAME = "sketchir_v1_extraction"

ENTITY_BUDGET = 12
RELATIONSHIP_BUDGET = 12
OPS_BUDGET = 6
SEGMENT_BUDGET = 64
CLARIFY_BUDGET = 8
POINTS_BUDGET = 64
LINK_BUDGET = 8
NOTES_BUDGET = 16
MEMBERS_BUDGET = 32

ENTITY_KINDS = ["rect", "circle", "polygon", "line", "arc", "path"]
FEATURE_KINDS = ["hole", "rect_cutout", "feature"]
DIMENSION_TYPES = [
    "linear", "diameter", "radius", "dimension",
    "angular", "thickness", "depth", "pitch", "chamfer", "offset",
    "center_distance", "bolt_circle_diameter",
]
OP_KINDS = ["extrude", "revolve"]
UNITS = ["mm", "in"]
VIEWS = ["front", "top", "side", "unknown"]


def grammar_mode() -> str:
    """``json_schema`` (default, enforced) · ``json_object`` (the old unenforced ask) ·
    ``off`` (no response_format at all). Read at call time so a deploy can flip it."""
    raw = (switch("FACTORY_VLM_JSON_SCHEMA", "") or "json_schema").strip().lower()
    if raw in ("0", "off", "none", "false"):
        return "off"
    if raw in ("json_object", "object", "legacy"):
        return "json_object"
    return "json_schema"


# ── building blocks ─────────────────────────────────────────────────────────


def _num() -> dict[str, Any]:
    return {"type": "number"}


def _str() -> dict[str, Any]:
    return {"type": "string"}


def _str_or_null() -> dict[str, Any]:
    return {"type": ["string", "null"]}


def _vec2(nullable: bool = False) -> dict[str, Any]:
    return {
        "type": ["array", "null"] if nullable else "array",
        "items": {"type": "number"},
        "minItems": 2,
        "maxItems": 2,
    }


def _bbox() -> dict[str, Any]:
    return {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}


def _str_list(max_items: int) -> dict[str, Any]:
    return {"type": "array", "items": {"type": "string"}, "maxItems": max_items}


def _array(item: dict[str, Any], max_items: int | None) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "array", "items": item}
    if max_items is not None and max_items > 0:
        out["maxItems"] = int(max_items)
    return out


def _obj(
    properties: dict[str, Any], required: list[str], *, additional: bool, nullable: bool = False
) -> dict[str, Any]:
    return {
        "type": ["object", "null"] if nullable else "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": additional,
    }


def _segment() -> dict[str, Any]:
    """§4.1 — one edge of a path: a line to a point, or an arc to it of a radius."""
    return _obj(
        {
            "kind": {"type": "string", "enum": ["line", "arc"]},
            "to": _vec2(),
            "radius": _num(),
            "sweep": {"type": "string", "enum": ["cw", "ccw"]},
            "large": {"type": "boolean"},
        },
        ["kind", "to"],
        additional=False,
    )


def _entity() -> dict[str, Any]:
    # Order: the prompt writes {"id","kind","corner","width","height"} for a rect,
    # {"id","kind","center","diameter"} for a circle, {"id","kind","start","closed",
    # "segments"} for a path.
    return _obj(
        {
            "id": _str(),
            "kind": {"type": "string", "enum": ENTITY_KINDS},
            "corner": _vec2(),
            "center": _vec2(),
            "width": _num(),
            "height": _num(),
            "diameter": _num(),
            "radius": _num(),
            "points": _array(_vec2(), POINTS_BUDGET),
            "start": _vec2(),
            "end": _vec2(),
            "closed": {"type": "boolean"},
            "segments": _array(_segment(), SEGMENT_BUDGET),
            "start_angle": _num(),
            "end_angle": _num(),
            "bbox": _bbox(),
            "confidence": _num(),
        },
        ["id", "kind"],
        additional=False,
    )


def _dimension() -> dict[str, Any]:
    # Order: {"type","id","value","target"} simple · {"type","id","dim_type","value",
    # "target","unit","bbox","confidence"} rich.
    return _obj(
        {
            "type": {"type": "string", "enum": DIMENSION_TYPES},
            "id": _str(),
            "dim_type": _str(),
            "value": _num(),
            "target": _str(),
            "unit": _str_or_null(),
            "bbox": _bbox(),
            "confidence": _num(),
        },
        ["type", "id", "value"],
        additional=False,
    )


def _feature() -> dict[str, Any]:
    # Order: {"kind","id","center","diameter"} hole · {"kind","id","feature_type",
    # "center","params","bbox","confidence","linked_dimensions","linked_ocr"} rich.
    return _obj(
        {
            "kind": {"type": "string", "enum": FEATURE_KINDS},
            "id": _str(),
            "feature_type": _str(),
            "center": _vec2(nullable=True),
            "corner": _vec2(),
            "width": _num(),
            "height": _num(),
            "diameter": _num(),
            "params": {"type": "object", "properties": {}, "required": [], "additionalProperties": True},
            "bbox": _bbox(),
            "confidence": _num(),
            "linked_dimensions": _str_list(LINK_BUDGET),
            "linked_ocr": _str_list(LINK_BUDGET),
        },
        ["kind", "id"],
        additional=False,
    )


def _relationship() -> dict[str, Any]:
    return _obj(
        {
            "id": _str(),
            "type": _str(),
            "members": _str_list(MEMBERS_BUDGET),
            "note": _str(),
            "confidence": _num(),
        },
        ["id", "type"],
        additional=False,
    )


def _manufacturing() -> dict[str, Any]:
    return _obj(
        {
            "material": _str_or_null(),
            "units": _str_or_null(),
            "surface_finish": _str_or_null(),
            "tolerance": _str_or_null(),
            "gdt": _str_list(NOTES_BUDGET),
            "heat_treatment": _str_or_null(),
            "thread_specs": _str_list(NOTES_BUDGET),
            "revision": _str_or_null(),
            "part_number": _str_or_null(),
            "general_notes": _str_list(NOTES_BUDGET),
        },
        [],
        additional=True,
        nullable=True,
    )


def _op() -> dict[str, Any]:
    return _obj(
        {
            "kind": {"type": "string", "enum": OP_KINDS},
            "profile": _str(),
            "height": _num(),
            "angle": _num(),
            "op": {"type": "string", "enum": ["add", "cut"]},
        },
        ["kind", "profile"],
        additional=False,
    )


def _clarify() -> dict[str, Any]:
    return _obj(
        {"code": _str(), "message_en": _str(), "message_ja": _str()},
        ["code", "message_en"],
        additional=False,
    )


def extraction_json_schema(
    *,
    dim_budget: int,
    feature_budget: int,
    entity_budget: int = ENTITY_BUDGET,
) -> dict[str, Any]:
    """The SketchIR v1 extraction document, bounded. A budget ``<= 0`` leaves that array
    unbounded — the same meaning the prompt gives ``FACTORY_QWEN9B_VL_DIM_BUDGET=0``."""
    return _obj(
        {
            "units": {"type": "string", "enum": UNITS},
            "view": {"type": "string", "enum": VIEWS},
            "entities": _array(_entity(), entity_budget),
            "dimensions": _array(_dimension(), dim_budget),
            "features": _array(_feature(), feature_budget),
            "relationships": _array(_relationship(), RELATIONSHIP_BUDGET),
            "manufacturing": _manufacturing(),
            "ops": _array(_op(), OPS_BUDGET),
            "clarify": _array(_clarify(), CLARIFY_BUDGET),
        },
        # `features` and `clarify` stay optional: the prompt's own stepped-shaft example
        # omits both, and a grammar that forbids the prompt's examples fights the model.
        ["units", "view", "entities", "dimensions", "ops"],
        additional=False,
    )


def response_format_for(mode: str, schema: dict[str, Any] | None) -> dict[str, Any] | None:
    """The OpenAI-shaped ``response_format`` for a mode; ``None`` means send nothing."""
    if mode == "json_schema" and schema is not None:
        return {
            "type": "json_schema",
            "json_schema": {"name": SCHEMA_NAME, "strict": True, "schema": schema},
        }
    if mode == "off":
        return None
    return {"type": "json_object"}


_REJECTION_MARKERS = ("response_format", "json_schema", "schema", "grammar")


def is_schema_rejection(status: int, text: str) -> bool:
    """Did the server refuse the GRAMMAR (not the drawing, not the model)?

    A 400/422 naming the field. A 400 about context length, an image, or the model is
    not this, and must keep its meaning — retrying those with a looser ask would turn a
    deployment fault into a slower deployment fault.
    """
    if status not in (400, 422):
        return False
    low = (text or "").lower()
    return any(marker in low for marker in _REJECTION_MARKERS)


# ── conformance (the subset above, nothing more) ────────────────────────────

_TYPE_CHECKS = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


def violations(schema: dict[str, Any], doc: Any, *, limit: int = 20) -> list[str]:
    """Where ``doc`` departs from ``schema``, as ``path: reason`` strings (at most ``limit``).

    Empty means the answer has the shape the grammar would have forced. Non-empty on an
    attempt that was SENT with the grammar means the server did not enforce it — which is
    worth knowing before the next bracket bug is blamed on the model.
    """
    out: list[str] = []

    def add(msg: str) -> bool:
        if len(out) < limit:
            out.append(msg)
        return len(out) < limit

    def walk(sch: dict[str, Any], val: Any, path: str) -> None:
        if len(out) >= limit:
            return
        raw_type = sch.get("type")
        types = raw_type if isinstance(raw_type, list) else ([raw_type] if raw_type else [])
        if types and not any(_TYPE_CHECKS.get(t, lambda _v: True)(val) for t in types):
            add(f"{path}: expected {'|'.join(types)}, got {type(val).__name__}")
            return
        if "enum" in sch and val not in sch["enum"]:
            add(f"{path}: {val!r} not in enum")
            return
        if isinstance(val, dict) and "properties" in sch:
            props = sch["properties"]
            for key in sch.get("required", []):
                if key not in val:
                    add(f"{path}: missing required {key!r}")
            if sch.get("additionalProperties", True) is False:
                for key in val:
                    if key not in props:
                        add(f"{path}: unexpected property {key!r}")
            for key, sub in props.items():
                if key in val:
                    walk(sub, val[key], f"{path}.{key}")
        if isinstance(val, list):
            lo, hi = sch.get("minItems"), sch.get("maxItems")
            if lo is not None and len(val) < lo:
                add(f"{path}: {len(val)} items < minItems {lo}")
            if hi is not None and len(val) > hi:
                add(f"{path}: {len(val)} items > maxItems {hi}")
            item = sch.get("items")
            if isinstance(item, dict):
                for i, v in enumerate(val):
                    walk(item, v, f"{path}[{i}]")

    walk(schema, doc, "$")
    return out


ALLOWED_KEYWORDS = frozenset(
    {"type", "enum", "properties", "required", "additionalProperties", "items", "minItems", "maxItems"}
)


def unsupported_keywords(
    schema: Any, path: str = "$", *, is_property_map: bool = False
) -> list[str]:
    """Every keyword in the tree that is outside the llama.cpp-safe subset — a test
    asserts this is empty, so no one adds a ``$ref`` that compiles on a laptop validator
    and fails on the box."""
    found: list[str] = []
    if not isinstance(schema, dict):
        return found
    if is_property_map:
        # keys of a properties map are property NAMES, not keywords
        for name, sub in schema.items():
            found.extend(unsupported_keywords(sub, f"{path}[{name}]"))
        return found
    for key, val in schema.items():
        if key not in ALLOWED_KEYWORDS:
            found.append(f"{path}.{key}")
        if key == "properties":
            found.extend(unsupported_keywords(val, f"{path}.properties", is_property_map=True))
        elif key == "items":
            found.extend(unsupported_keywords(val, f"{path}.items"))
    return found


def objects_missing_additional_properties(schema: Any, path: str = "$") -> list[str]:
    """Object schemas that leave ``additionalProperties`` implicit. llama.cpp reads the
    omission as ``false`` and JSON Schema as ``true``; the grammar must not depend on
    which reader it meets."""
    found: list[str] = []
    if not isinstance(schema, dict):
        return found
    types = schema.get("type")
    types = types if isinstance(types, list) else [types]
    if "object" in types and "additionalProperties" not in schema:
        found.append(path)
    for name, sub in (schema.get("properties") or {}).items():
        found.extend(objects_missing_additional_properties(sub, f"{path}.{name}"))
    if isinstance(schema.get("items"), dict):
        found.extend(objects_missing_additional_properties(schema["items"], f"{path}[]"))
    return found


# ── referential integrity (what a JSON Schema cannot say) ───────────────────


def dangling_targets(doc: Any, *, limit: int = 20) -> list[str]:
    """Dimensions whose ``target`` names nothing the document declares.

    WHY THIS IS SEPARATE. ``violations`` checks the document against the schema, and a JSON
    Schema cannot express "this string must equal an ``id`` defined elsewhere in the same
    document" — it is a cross-field constraint, not a shape. So a response can be perfectly
    schema-conformant and still be internally inconsistent.

    MEASURED (complex_drawing_1, 2026-09-05). The model returned one ``rect``, **no
    features**, and nine linear dimensions targeting ``h1``..``h9`` — nine holes it
    dimensioned and never created. ``grammar=json_schema`` with ``schema_violations=[]``:
    the shape was right and the content referred to nothing. Downstream, ``verify`` saw nine
    dimensions that "do not match resolved geometry" and raised ``dimension_mismatch``,
    which reads as *our numbers disagree* when the truth is *the model skipped the holes*.

    A target may name an entity or a feature id, or an attribute of one (``plate.w``), so
    only the part before the first ``.`` has to resolve.
    """
    if not isinstance(doc, dict):
        return []
    known: set[str] = set()
    for key in ("entities", "features"):
        for item in doc.get(key) or []:
            if isinstance(item, dict) and item.get("id") is not None:
                known.add(str(item["id"]))
    out: list[str] = []
    for i, dim in enumerate(doc.get("dimensions") or []):
        if not isinstance(dim, dict):
            continue
        target = str(dim.get("target") or "").strip()
        if not target:
            continue
        root = target.split(".", 1)[0]
        if root and root not in known:
            out.append(f"$.dimensions[{i}].target: {target!r} names no entity or feature")
            if len(out) >= limit:
                break
    return out
