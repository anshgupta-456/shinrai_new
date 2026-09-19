"""§7.3 — INTERPRET response schema. No coordinate-shaped names.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

FORBIDDEN = (
    "bbox",
    "center",
    "points",
    "x",
    "y",
    "cx",
    "cy",
    "width_px",
    "height_px",
    "radius_px",
    "diameter_mm",
)

FEATURE_PROPERTIES = {
    "feature_type": {"type": "string"},
    "role": {
        "type": "string",
        "enum": [
            "width",
            "height",
            "thickness",
            "quantity",
            "feature",
            "reference",
            "struck",
        ],
    },
    "count": {"type": "number"},
    "geometry_refs": {"type": "array", "items": {"type": "string"}},
    "linked_ocr": {"type": "array", "items": {"type": "string"}},
    "confidence": {"type": "number"},
}


def schema():
    return {
        "type": "object",
        "properties": {
            "features": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": dict(FEATURE_PROPERTIES),
                    "additionalProperties": False,
                    "required": ["feature_type"],
                },
            }
        },
        "required": ["features"],
        "additionalProperties": False,
    }
