"""Engineering IR re-export + unknown-literal carry — spec §1.2 / §7A.4.

Kernel `SemanticFeature` is not in this checkout. This module is the thin
carrier the 0c gate needs: an unrecognised enum never returns `ir: null`.
When the kernel tree is present this file becomes a re-export plus
`carry_unknown`.
"""
from __future__ import annotations

from typing import Any

KNOWN_STATUS = frozenset(
    {"proposed", "verified", "modified", "rejected", "added", "unknown", "failed"}
)


def parse_feature(raw: dict[str, Any]) -> dict[str, Any]:
    status = str(raw.get("status") or "proposed")
    mapped = {name: (name, name, False) for name in KNOWN_STATUS}
    out_status, raw_status, unknown = mapped.get(status, ("unknown", status, True))
    feature = dict(raw)
    feature["status"] = out_status
    feature["raw_status"] = raw_status
    feature["status_unknown"] = unknown
    return feature


def parse_document(raw: dict[str, Any] | None) -> dict[str, Any]:
    body = raw or {}
    features = [parse_feature(dict(item)) for item in body.get("features") or ()]
    return {
        "features": features,
        "dimensions": list(body.get("dimensions") or ()),
        "relationships": list(body.get("relationships") or ()),
        "constraints": list(body.get("constraints") or ()),
    }
