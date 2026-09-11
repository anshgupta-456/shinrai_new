"""A flat sheet part must not be built as a formed angle.

MEASURED 2026-09-11 on `407-260624-1798-HX-CAD-407` — a FLAT 1394 x 654 x 4t SUS304
blank, 2 枚, drawn as a plain L-shaped outline with no bend line anywhere on it.

The doc lane read it correctly and wrote "1394 x 654 mm Sheet Metal Part (L-Shape)".
`classify_part_family` answers SHEET_METAL_BEND to the words "sheet metal", and
`ir_from_constraints` routed on the family NAME alone:

    if family in ("sheet_metal_bend", "l_profile"):
        ir = _l_profile_ir_from_graph(...)

so the flat blank became a formed bracket. A bracket needs a third dimension the drawing
never gives, so the pipeline invented one — 228.89999999999998 mm, carried as
`synthetic_dimension`, on no dimension line of that sheet. An earlier run of the SAME
file produced a 4 mm L-section extruded 259 mm instead: a sliver in an apparently empty
viewer.

`cad_j_repair.bend_evidence` already carries the rule, written after the same class of
failure turned a flat 80 x 80 x 8 flange into a 160 mm bracket: "A radius is not a bend.
Two numbers are not a bend. The words above are." Only the REPAIR path asked it. These
tests pin that the CONSTRUCTION path asks it too.
"""
from __future__ import annotations

from factory_kernel.cad_j_repair import bend_evidence

# The verbatim head of the doc-lane markdown for that drawing.
FLAT_SHEET_TEXT = (
    "# 1394 x 654 mm Sheet Metal Part (L-Shape)\n"
    "| **Material** | SUS304, 2B, 4t |\n"
    "| **Quantity** | 2枚 (2 pieces) |\n"
    "**Total Width:** 1394 mm\n**Total Height:** 654 mm\n"
    "**Top Section Height:** 394 mm\n**Bottom Section Height:** 260 mm\n"
    "**Left Section Width:** 740 mm\n"
)


def test_this_drawing_carries_no_bend_evidence() -> None:
    """The premise. Nothing on the sheet says the part is bent."""
    assert bend_evidence(FLAT_SHEET_TEXT) is None


def test_the_words_sheet_metal_are_not_bend_evidence() -> None:
    """Sheet metal is a MATERIAL LANE, not an operation. Flat parts are sheet metal."""
    assert bend_evidence("sheet metal part") is None
    assert bend_evidence("Sheet Metal Part (L-Shape)") is None


def test_real_bend_words_still_count() -> None:
    """The gate must not cost the forming lane the drawings it exists for."""
    assert bend_evidence("曲げ加工") is not None
    assert bend_evidence("展開図") is not None


def test_a_radius_is_not_a_bend() -> None:
    """The rule that was written after a flat R5 flange became a 160 mm bracket."""
    assert bend_evidence("4-R5 corners 80 x 80 x 8") is None


# --- the construction path, pinned at the source -----------------------------------
# `ir_from_constraints` needs the whole graph to run end-to-end; the gate is pinned
# where it is applied, because this branch has shipped ungated once already.

def _src() -> str:
    import io
    from pathlib import Path

    return io.open(
        Path(__file__).resolve().parents[1]
        / "factory_kernel" / "ir_from_constraints.py",
        encoding="utf-8",
    ).read()


def test_the_construction_path_asks_for_bend_evidence() -> None:
    src = _src()
    assert "from factory_kernel.cad_j_repair import bend_evidence" in src
    assert "if bend_evidence(ocr_text) is None:" in src


def test_without_evidence_it_falls_back_to_a_flat_plate() -> None:
    """Not to `unknown`, which emits nothing: the drawing IS a flat part and the
    operator is entitled to the development."""
    src = _src()
    gate = src.index("if bend_evidence(ocr_text) is None:")
    assert 'family = "plate"' in src[gate:gate + 200]


def test_the_gate_runs_before_the_l_profile_branch() -> None:
    src = _src()
    gate = src.index("if bend_evidence(ocr_text) is None:")
    branch = src.index('if family in ("sheet_metal_bend", "l_profile"):\n        ir =')
    assert gate < branch
