"""§7.3 — INTERPRET response schema. Read values yes, coordinates never.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

THE SCHEMA FORBADE ITS OWN ANSWER. `diameter_mm` sat in `FORBIDDEN` beside
`bbox` and `center`, and the brief told the reader *"do not write
millimetres"* — so the one lane that can read `9 × 30 × t2` off a sheet had
nowhere to put it. `596-BIN` shipped an IR with one dimension and no sized
feature while the model had already read all three.

A READ VALUE AND A COORDINATE ARE NOT THE SAME RISK. A model's own bbox
scored **IoU≈0** on this stack; that is why the ink lane owns position and
why every coordinate-shaped key below stays refused, in the schema and not
merely in the prompt. A number read off the page is a READING — rank `vlm`
= 5 in §5.2, level with `ocr_callout` and `ink_span`, never above a
measured span. It carries `value_source` and the `linked_ocr` id it came
from, so S5 BIND can RANK it against the ink instead of believing it.

Nothing here locates anything: every field is a length, a count or the
provenance of one.
"""
from __future__ import annotations

#: Coordinate-shaped keys. Refused in the schema itself, because a prompt
#: rule is probabilistic and this is not — `additionalProperties: False`
#: makes an emitted coordinate a schema violation rather than a value some
#: later stage has to notice and strip.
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
)

#: What a reader MAY report. Each is a magnitude the sheet states in text,
#: which is the one thing a vision lane reads better than the ink lane
#: measures it — a `t2.0` gauge is written and never drawn to scale.
VALUE_PROPERTIES = {
    "value_mm": {"type": "number"},
    "diameter_mm": {"type": "number"},
    "thickness_mm": {"type": "number"},
    "pitch_mm": {"type": "number"},
    "pcd_mm": {"type": "number"},
    "corner_radius_mm": {"type": "number"},
    "quantity": {"type": "number"},
    #: The value's own provenance, stated by the reader. `read` is the only
    #: legal answer: a value the model inferred rather than read has no
    #: `linked_ocr` to rank and is not evidence.
    "value_source": {"type": "string", "enum": ["read"]},
}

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
    **VALUE_PROPERTIES,
}


def value_keys():
    """The read-value field names, for the lane that ranks them.

    S5 BIND must not carry its own copy of this list: a field added here
    and forgotten there is a reading that arrives and is never ranked."""
    return tuple(VALUE_PROPERTIES)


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
