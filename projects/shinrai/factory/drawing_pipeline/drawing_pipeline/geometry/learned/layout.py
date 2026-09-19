"""§6.1.1 layout — title block / tables / view frames. Labels, not extents."""
from __future__ import annotations


def propose(*, regions=(), weights=None, **_discarded):
    del weights
    return tuple(
        {
            "kind": region.get("kind", "layout"),
            "bbox": region["bbox"],
            "producer": "layout",
            "ok": True,
        }
        for region in regions
    )
