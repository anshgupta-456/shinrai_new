"""OCR-only fallback must fail-closed on complex drawings (the ø11-disk bug)."""
from __future__ import annotations

import sys
from pathlib import Path

_VISION = Path(__file__).resolve().parent.parent.parent / "vision"
if str(_VISION) not in sys.path:
    sys.path.insert(0, str(_VISION))

from extract_hybrid import _fallback_ir_from_ocr, _harvest_plate_dims  # noqa: E402

from factory_kernel.ir import parse_sketch_ir  # noqa: E402


def _payload(text: str) -> dict:
    return {"chunks": [{"content": text}], "regions": []}


def test_harvest_bare_dims_skips_noise():
    text = "272\n200\n2026年 3月3日\nTEL 048-222-9830\n数量 6\n102 60"
    vals = _harvest_plate_dims(text)
    assert 272.0 in vals and 200.0 in vals
    assert 2026.0 not in vals  # date year excluded via noise line
    assert 6.0 not in vals  # quantity line excluded


def test_633_like_drawing_does_not_ship_a_disk():
    """A plate with every hole it calls out, and an honest word about where they are.

    This used to assert `complex_drawing` -- "6 expected, 2 modelled". That clarify was
    a symptom: the reader could hold only ONE callout, so it emitted the `2-ø7` and
    dropped the `4-ø7`. Both are read now, so the count no longer falls short and the
    underfit correctly stops firing. What is still true is that nothing on this sheet
    told the reader WHERE the six holes sit, and that is what the operator is told
    instead (`hole_position`). Getting the count right must not make the drawing look
    finished (2026-09-11).
    """
    # OCR of the 633 drawing: counterbore ø11, through ø7, plate outline bare numbers
    text = "2-ø7 キリ通し ø11 ザグリ深さ2 (ウラ) 4-ø7 キリ通し ø11 272 200 102 60 t9"
    ir = _fallback_ir_from_ocr(_payload(text))
    assert ir is not None
    # Must reconstruct a plate outline (not a lone disk)
    kinds = [e["kind"] for e in ir["entities"]]
    assert "rect" in kinds
    assert "circle" not in kinds or ir.get("features")

    # Every hole the sheet calls out: 2-ø7 plus 4-ø7.
    features = ir.get("features") or []
    assert len(features) == 6, features
    assert {f["diameter"] for f in features} == {7.0}

    # ...and it still does not pass unreviewed, because the places are a lay-out.
    codes = {c.get("code") for c in (ir.get("clarify") or [])}
    assert "hole_position" in codes, codes
    assert (ir.get("metadata") or {}).get("holes_placed_from") == "callout_layout"
    assert not parse_sketch_ir(ir).ok


def test_simple_single_hole_plate_still_ok():
    text = "plate 100 x 50 t=3 ø10"
    ir = _fallback_ir_from_ocr(_payload(text))
    assert ir is not None
    parsed = parse_sketch_ir(ir)
    # One hole callout (no multi-callout) → no complexity block
    assert not any(c.code == "complex_drawing" for c in (parsed.clarify or []))
