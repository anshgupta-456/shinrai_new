"""EngineeringIR v2 — the HITL validation envelope over SketchIR.

Design: docs/planning/hitl-v2-design.md §3. The envelope is ADDITIVE: `sketch_ir`
inside it stays the untouched geometry contract every existing consumer reads.
The envelope adds, per element, provenance + confidence + a status lifecycle
(proposed → verified/modified/rejected/deleted; operator-created = added) with an
append-only history whose entry 0 is always the AI's original proposal.

Element keys are collection-qualified ("entity:plate", "feature:h1",
"dimension:d_w", "op:0") because ids are only unique within a collection.

The validated projection — sketch_ir filtered to verified/modified/added elements
with operator values applied — is the ONLY input CAD generation may consume;
projecting an envelope that still has proposed elements raises (fail-closed).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
from typing import Any

PROPOSED = "proposed"
VERIFIED = "verified"
MODIFIED = "modified"
REJECTED = "rejected"
DELETED = "deleted"
ADDED = "added"
ELEMENT_STATUSES = (PROPOSED, VERIFIED, MODIFIED, REJECTED, DELETED, ADDED)
RESOLVED_STATUSES = (VERIFIED, MODIFIED, REJECTED, DELETED, ADDED)
PROJECTED_STATUSES = (VERIFIED, MODIFIED, ADDED)

JOB_EXTRACTED = "extracted"
JOB_IN_REVIEW = "in_review"
JOB_VALIDATED = "validated"

# Lane-default confidences until producers report their own (documented estimates,
# same philosophy as the hitl_metrics cost model — tunable, never silently wrong).
_SOURCE_CONFIDENCE = {"ocr": 0.9, "vlm": 0.6, "merge": 0.35, "cv": 0.5}

_COLLECTIONS = ("entities", "features", "dimensions", "relationships", "ops")
_COLLECTION_PREFIX = {"entities": "entity", "features": "feature",
                      "dimensions": "dimension", "relationships": "relationship",
                      "ops": "op"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _element_key(collection: str, item: dict[str, Any], index: int) -> str:
    prefix = _COLLECTION_PREFIX[collection]
    ident = str(item.get("id") or index)
    return f"{prefix}:{ident}"


def _infer_source(collection: str, item: dict[str, Any], metadata: dict[str, Any]) -> str:
    """Provenance from the merge layer's existing conventions (no merge rewrite):
    OCR-harvested dimensions carry an `ocr_` id prefix; midline-redistributed hole
    positions are recorded in metadata.hole_normalize (fabricated → 'merge');
    topology otherwise comes from the vision lane."""
    if collection == "dimensions":
        return "ocr" if str(item.get("id") or "").startswith("ocr_") else "vlm"
    if collection == "features":
        adjusted = ((metadata.get("hole_normalize") or {}).get("adjusted") or 0)
        return "merge" if adjusted else "vlm"
    if collection == "ops":
        return "ocr" if any(
            str(d.get("id") or "") == "ocr_thickness"
            for d in metadata.get("_dimensions_cache") or []
        ) else "vlm"
    return "vlm"


def build_envelope(
    sketch_ir: dict[str, Any],
    *,
    created_by: str = "pipeline",
    pipeline_sha: str | None = None,
) -> dict[str, Any]:
    """Wrap a merged SketchIR dict into a v2 envelope; every element proposed."""
    ir = copy.deepcopy(sketch_ir)
    metadata = dict(ir.get("metadata") or {})
    metadata["_dimensions_cache"] = list(ir.get("dimensions") or [])
    creator = f"{created_by}@{pipeline_sha}" if pipeline_sha else created_by
    ts = _now()

    elements: dict[str, dict[str, Any]] = {}
    for collection in _COLLECTIONS:
        for index, item in enumerate(ir.get(collection) or []):
            if not isinstance(item, dict):
                continue
            key = _element_key(collection, item, index)
            # Prefer provenance the detector reported on the element itself
            # (SemanticFeature/SemanticDimension carry source/confidence/bbox and
            # feature↔dimension/OCR links); fall back to the merge-convention
            # inference for the legacy hole/rect/linear items that don't.
            explicit_source = item.get("source")
            source = str(explicit_source) if explicit_source else _infer_source(collection, item, metadata)
            conf = item.get("confidence")
            confidence = float(conf) if isinstance(conf, (int, float)) else _SOURCE_CONFIDENCE.get(source, 0.5)
            bbox = item.get("bbox")
            location = list(bbox) if isinstance(bbox, (list, tuple)) and bbox else None
            etype = str(
                item.get("feature_type") or item.get("dim_type")
                or item.get("kind") or item.get("type") or collection[:-1]
            )
            elements[key] = {
                "id": key,
                "type": etype,
                "collection": collection,
                "status": PROPOSED,
                "source": source,
                "confidence": confidence,
                "page": item.get("page") or metadata.get("source_page") or 1,
                "location": location,      # bbox from the detector when present, else None
                "linked_dimensions": list(item.get("linked_dimensions") or []),
                "linked_ocr": list(item.get("linked_ocr") or []),
                "reasoning": item.get("reasoning"),
                "created_by": creator,
                "modified_by": None,
                "history": [{
                    "ts": ts, "actor": creator, "action": PROPOSED,
                    "value": copy.deepcopy(item),
                }],
            }

    # Prefer the typed manufacturing block (promoted out of loose metadata); fall
    # back to metadata for backward compatibility with pre-manufacturing IRs.
    mfg = ir.get("manufacturing") if isinstance(ir.get("manufacturing"), dict) else {}
    document = {
        "material": mfg.get("material") or metadata.get("material"),
        "thickness_mm": metadata.get("sheet_thickness_mm") or metadata.get("thickness_mm"),
        "part_name": mfg.get("part_name") or metadata.get("part_name"),
        "part_number": mfg.get("part_number") or metadata.get("part_number"),
        "drawing_number": mfg.get("drawing_number") or metadata.get("drawing_number"),
        "revision": mfg.get("revision") or metadata.get("revision"),
        "quantity": metadata.get("quantity"),
        "surface_finish": mfg.get("surface_finish") or metadata.get("surface_finish"),
        "tolerance": mfg.get("tolerance") or metadata.get("tolerance"),
        "heat_treatment": mfg.get("heat_treatment") or metadata.get("heat_treatment"),
        "thread_specs": list(mfg.get("thread_specs") or []),
        "gdt": list(mfg.get("gdt") or []),
        "general_notes": list(mfg.get("general_notes") or []),
        "notes": metadata.get("notes"),
        "ocr_text": metadata.get("ocr_text"),
        "ocr_lane": metadata.get("doc_markdown_lane"),
    }

    envelope = {
        "schema": "engineering-ir/v2",
        "created_at": ts,
        "created_by": creator,
        "sketch_ir": ir,
        "elements": elements,
        "document": document,
        "validation": {
            "state": JOB_EXTRACTED,
            "validated_by": None,
            "validated_at": None,
            "counts": _counts(elements),
        },
    }
    return envelope


def _counts(elements: dict[str, dict[str, Any]]) -> dict[str, int]:
    out = {s: 0 for s in ELEMENT_STATUSES}
    for e in elements.values():
        out[e["status"]] = out.get(e["status"], 0) + 1
    return out


def _find_ir_item(envelope: dict[str, Any], element: dict[str, Any]) -> tuple[list, int]:
    collection = envelope["sketch_ir"].get(element["collection"]) or []
    prefix, _, ident = element["id"].partition(":")
    for i, item in enumerate(collection):
        if isinstance(item, dict) and str(item.get("id") or i) == ident:
            return collection, i
    raise KeyError(f"element {element['id']} has no backing SketchIR item")


def transition(
    envelope: dict[str, Any],
    element_id: str,
    action: str,
    *,
    actor: str,
    value: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Apply one operator action; returns the event record. Mutates the envelope.

    The AI original (history[0]) is never touched; `modify` writes the new value
    into the backing SketchIR item so legacy consumers (preview, verify) see the
    operator's geometry, while before/after live in history.
    """
    if action not in (VERIFIED, MODIFIED, REJECTED, DELETED):
        raise ValueError(f"unknown action {action!r}")
    if envelope["validation"]["state"] == JOB_VALIDATED:
        raise ValueError("job already validated — reopen before editing")
    element = envelope["elements"].get(element_id)
    if element is None:
        raise KeyError(f"unknown element {element_id!r}")
    if action == MODIFIED and not isinstance(value, dict):
        raise ValueError("modify requires a value object")

    before = None
    if action == MODIFIED:
        collection, idx = _find_ir_item(envelope, element)
        before = copy.deepcopy(collection[idx])
        merged = {**collection[idx], **value}
        changed = any(collection[idx].get(k) != v for k, v in value.items() if k != "source")
        if element.get("collection") == "dimensions" and changed:
            # A number a human typed outranks every machine reading — that is what
            # `operator` at the top of _EVIDENCE_RANK means, and it is only true if
            # the write path says so. Without this, an operator correcting ocr_w from
            # 991 to 495 kept `extent_guess`, ranked 1, lost to every sibling, and the
            # resolved width came back as the value the human had just overwritten.
            # Only when something actually changed: a whole-row payload on a verify
            # click must not launder an unedited machine reading into human authority.
            merged["source"] = "operator"
        elif element.get("collection") == "dimensions":
            merged["source"] = collection[idx].get("source")
        collection[idx] = merged

    event = {
        "ts": _now(), "actor": actor, "action": action,
        "element_id": element_id,
        "before": before,
        "value": copy.deepcopy(value) if value else None,
    }
    element["status"] = action
    element["modified_by"] = actor
    element["history"].append({k: event[k] for k in ("ts", "actor", "action", "value")})
    envelope["validation"]["counts"] = _counts(envelope["elements"])
    if envelope["validation"]["state"] == JOB_EXTRACTED:
        envelope["validation"]["state"] = JOB_IN_REVIEW
    return event


def add_element(
    envelope: dict[str, Any],
    collection: str,
    item: dict[str, Any],
    *,
    actor: str,
) -> tuple[str, dict[str, Any]]:
    """Operator-created element: lands in SketchIR AND the envelope as `added`."""
    if collection not in _COLLECTIONS:
        raise ValueError(f"unknown collection {collection!r}")
    if envelope["validation"]["state"] == JOB_VALIDATED:
        raise ValueError("job already validated — reopen before editing")
    items = envelope["sketch_ir"].setdefault(collection, [])
    if not item.get("id") and collection != "ops":
        item = {**item, "id": f"user_{len(items) + 1}"}
    if collection == "dimensions":
        # Stamped here, overwriting whatever the client sent, for the same reason
        # `_normalize_vision_ir` overwrites a model-supplied source: provenance is
        # asserted by the path that knows, never by the payload.
        item = {**item, "source": "operator"}
    items.append(item)
    key = _element_key(collection, item, len(items) - 1)
    ts = _now()
    _bbox = item.get("bbox")
    envelope["elements"][key] = {
        "id": key,
        "type": str(
            item.get("feature_type") or item.get("dim_type")
            or item.get("kind") or item.get("type") or collection[:-1]
        ),
        "collection": collection,
        "status": ADDED,
        "source": "operator",
        "confidence": 1.0,
        "page": None,
        "location": list(_bbox) if isinstance(_bbox, (list, tuple)) and _bbox else None,
        "linked_dimensions": list(item.get("linked_dimensions") or []),
        "linked_ocr": list(item.get("linked_ocr") or []),
        "reasoning": item.get("reasoning"),
        "created_by": actor,
        "modified_by": None,
        "history": [{"ts": ts, "actor": actor, "action": ADDED, "value": copy.deepcopy(item)}],
    }
    envelope["validation"]["counts"] = _counts(envelope["elements"])
    if envelope["validation"]["state"] == JOB_EXTRACTED:
        envelope["validation"]["state"] = JOB_IN_REVIEW
    event = {"ts": ts, "actor": actor, "action": ADDED, "element_id": key,
             "before": None, "value": copy.deepcopy(item)}
    return key, event


def validate_job(envelope: dict[str, Any], *, actor: str) -> dict[str, Any]:
    """Job-level gate: every element resolved → state=validated. Fail-closed."""
    pending = [k for k, e in envelope["elements"].items() if e["status"] == PROPOSED]
    if pending:
        raise ValueError(f"{len(pending)} element(s) still proposed: {pending[:5]}")
    envelope["validation"].update(
        state=JOB_VALIDATED, validated_by=actor, validated_at=_now(),
        counts=_counts(envelope["elements"]),
    )
    return {"ts": envelope["validation"]["validated_at"], "actor": actor,
            "action": "job_validated", "element_id": None, "before": None, "value": None}


def validated_projection(envelope: dict[str, Any]) -> dict[str, Any]:
    """SketchIR containing ONLY verified/modified/added elements — the sole CAD input."""
    if envelope["validation"]["state"] != JOB_VALIDATED:
        raise ValueError("projection requires a validated job (fail-closed)")
    ir = copy.deepcopy(envelope["sketch_ir"])
    for collection in _COLLECTIONS:
        items = ir.get(collection) or []
        kept = []
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            key = _element_key(collection, item, index)
            element = envelope["elements"].get(key)
            if element is None or element["status"] in PROJECTED_STATUSES:
                kept.append(item)
        ir[collection] = kept
    return ir


_GEOMETRIC_DIM_TYPES = ("linear", "diameter", "radius")


def restore_machine_provenance(
    submitted: dict[str, Any], stored: dict[str, Any] | None
) -> dict[str, Any]:
    """What the stored job knew about its own reading survives a client that dropped it.

    The Review form PATCHes a whole IR back, and a client with no reason to carry
    `position_source` or the evidence metadata drops them -- so a laid-out or
    model-placed hole came back `read` (the schema default) and a degraded, unread or
    inferred reading came back clean (audit 2026-09-24, A7). Same rule as the dimension
    stamp above, decided by DIFF against the stored job:

    * a feature whose centre is UNCHANGED gets its stored `position_source` back;
    * a feature the operator MOVED keeps what the client sent -- a human placed it;
    * metadata keys the stored job had and the submission lacks are restored.
    """
    if not isinstance(stored, dict):
        return submitted
    out = dict(submitted)
    before = {
        str(f.get("id")): f for f in (stored.get("features") or [])
        if isinstance(f, dict) and f.get("id") and f.get("position_source")
    }
    feats: list[Any] = []
    for f in out.get("features") or []:
        if isinstance(f, dict) and not f.get("position_source"):
            prev = before.get(str(f.get("id")))
            if prev is not None and list(prev.get("center") or []) == list(f.get("center") or []):
                f = {**f, "position_source": prev["position_source"]}
        feats.append(f)
    if feats:
        out["features"] = feats
    stored_meta = stored.get("metadata") if isinstance(stored.get("metadata"), dict) else {}
    meta = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else {}
    for key, value in stored_meta.items():
        if key != "verify_report" and key not in meta:
            meta[key] = value
    out["metadata"] = meta
    return out


def stamp_operator_dimension_edits(
    submitted: dict[str, Any], stored: dict[str, Any] | None
) -> dict[str, Any]:
    """Provenance for a WHOLE-IR operator submission, decided by diff, never by blanket.

    The Review form PATCHes the entire IR back. Most of its dimensions are the machine's,
    round-tripped unchanged and often without their `source` (the client has no reason
    to carry it). Stamping all of them `operator` would launder every machine guess into
    human authority; stamping none leaves a real correction at the bottom of the rank
    table, which is the measured defect. So, per dimension id against the stored job:

    * unchanged  → the stored provenance is RESTORED (the client may have dropped it);
    * value changed, or not in the stored IR at all → `operator`.

    With no stored IR to diff against nothing is stamped: absence of evidence is not
    evidence of a human edit.
    """
    out = dict(submitted)
    dims = list(out.get("dimensions") or [])
    if stored is None or not isinstance(stored, dict):
        out["dimensions"] = dims
        return out
    before = {
        str(d.get("id")): d
        for d in (stored.get("dimensions") or [])
        if isinstance(d, dict) and d.get("id")
    }
    stamped: list[dict[str, Any]] = []
    for d in dims:
        if not isinstance(d, dict) or str(d.get("type")) not in _GEOMETRIC_DIM_TYPES:
            stamped.append(d)
            continue
        prev = before.get(str(d.get("id")))
        item = dict(d)
        if prev is None:
            item["source"] = "operator"
        else:
            same = all(
                prev.get(k) == item.get(k) for k in ("value", "target", "type")
            )
            item["source"] = prev.get("source") if same else "operator"
        stamped.append(item)
    out["dimensions"] = stamped
    return out
