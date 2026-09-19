"""§6.1.1 JIS symbols — a box is a crop hint, never a measured diameter."""
from __future__ import annotations


def propose(*, boxes=(), weights=None, **_discarded):
    del weights
    return tuple(
        {
            "kind": "symbol",
            "label": box.get("label", ""),
            "bbox": box["bbox"],
            "producer": "symbols",
            "ok": True,
        }
        for box in boxes
    )
