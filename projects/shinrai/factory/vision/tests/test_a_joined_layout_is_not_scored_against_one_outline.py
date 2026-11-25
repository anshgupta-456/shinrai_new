"""A joined multi-part document is a layout of several parts, not the view of any one page outline.

MEASURED 2026-10-21 on a correct three-part sheet: `reprojection_mismatch` at front IoU 0.05, because
the whole layout was compared with a single silhouette.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from factory_kernel.ir import parse_sketch_ir  # noqa: E402
from reprojection_masks import reprojection_report  # noqa: E402


def _ir(meta: dict):
    return parse_sketch_ir({
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 30.0, "height": 100.0}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.0, "op": "add"}],
        "features": [], "dimensions": [], "clarify": [], "metadata": meta,
    }).ir


def test_a_joined_document_is_not_scored_even_with_a_page(tmp_path) -> None:
    page = tmp_path / "p.png"
    page.write_bytes(b"not read: the joined document is refused first")
    assert reprojection_report(_ir({"keep_all_bodies": True}), page) is None
    assert reprojection_report(_ir({"pages_modelled": [1, 2]}), page) is None
