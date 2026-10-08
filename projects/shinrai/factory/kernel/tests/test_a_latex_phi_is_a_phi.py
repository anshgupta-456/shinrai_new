"""A hole size the doc lane writes in LaTeX is still a stated size.

MEASURED 2026-09-24 on 7098-260302-1668-TN: the doc lane wrote the sheet's only hole size
as `3-$\\phi$24.5` and `**Diameter:** $\\phi$24.5`; the OCR had dropped the symbol
(`3-24.5`). `stated_hole_sizes` returned [], so nothing checked the three ink-measured
holes (Ø23.26, 23.26, 25.51) against the print, and the part shipped `quote_ready`.
"""
from __future__ import annotations

from factory_kernel.feature_cap import stated_hole_sizes
from factory_kernel.merge import merge_sketch_ir, normalize_symbols, parse_ocr_dimensions

_DOC_LANE = "* **Quantity:** 3\n* **Diameter:** $\\phi$24.5\n| **Hole Count** | 3 | 3-$\\phi$24.5 |\n"


def test_latex_phi_reads_as_phi() -> None:
    assert normalize_symbols("3-$\\phi$24.5") == "3-φ24.5"
    assert normalize_symbols("$\\varnothing$ 12 and 40 $\\times$ 20 $\\pm$0.1") == "φ 12 and 40 × 20 ±0.1"
    assert any(d.kind == "diameter" and d.value == 12.0
               for d in parse_ocr_dimensions("$\\varnothing$ 12"))


def test_other_latex_is_left_alone() -> None:
    assert normalize_symbols("$\\Omega$ and \\Omicron") == "$\\Omega$ and \\Omicron"
    assert normalize_symbols("plain φ10") == "plain φ10"


def test_the_stated_size_is_seen() -> None:
    assert 24.5 in stated_hole_sizes(_DOC_LANE)
    assert any(d.kind == "diameter" and d.value == 24.5 for d in parse_ocr_dimensions(_DOC_LANE))


def test_a_measured_hole_near_it_is_snapped_to_the_print() -> None:
    ir = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 338.0, "height": 210.0}],
        "dimensions": [], "clarify": [],
        "features": [
            {"kind": "hole", "id": "h1", "center": [65.0, 160.4], "diameter": 25.51},
            {"kind": "hole", "id": "h2", "center": [65.0, 59.9], "diameter": 23.8},
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 6.0}],
        "metadata": {},
    }
    out = merge_sketch_ir(ir, {"chunks": [{"content": _DOC_LANE}], "metadata": {}})
    assert sorted(f["diameter"] for f in out["features"] if f["kind"] == "hole") == [24.5, 24.5]
