"""A repair that replaces THE part may not run on a document of several.

MEASURED 2026-09-14 on 452-260702-100-KS-452, and it is the complaint that started this
work arriving in reverse. `_repair_bend_to_l_profile` rebuilds the IR from the
constraint graph and RETURNS that rebuild -- one part, one profile. It had never fired
on a joined multi-page document because the join dropped every page's `ocr_text`, so
`曲げ` was invisible. The moment the pages carried their own text into the join, it fired
on the COMBINED three-part IR and returned a single `l_profile`: the operator went from
three flat plates to one formed L and two parts that had simply vanished.

The bend belongs to a page and is repaired there, by `_repair_child_page`, before the
pages are joined. What this refuses is the whole-document rebuild.
"""
from __future__ import annotations

from factory_kernel.cad_j_repair import _repair_bend_to_l_profile

OCR = "t3.2 L曲げ (ミガキ) 70 x 66.5 l=2582"


def _ir(n_parts: int) -> dict:
    return {
        "units": "mm",
        "view": "front",
        "entities": [
            {"kind": "rect", "id": f"p{i}_plate", "corner": [i * 400.0, 0.0],
             "width": 300.0, "height": 70.0}
            for i in range(1, n_parts + 1)
        ],
        "dimensions": [
            {"type": "linear", "id": f"p{i}_w", "value": 300.0, "target": f"p{i}_plate.w"}
            for i in range(1, n_parts + 1)
        ],
        "features": [],
        "ops": [
            {"kind": "extrude", "profile": f"p{i}_plate", "height": 3.2, "op": "add"}
            for i in range(1, n_parts + 1)
        ],
        "metadata": {"ocr_text": OCR},
    }


def test_one_part_is_still_repaired() -> None:
    """The repair's whole reason for existing, unchanged."""
    out = _repair_bend_to_l_profile(_ir(1), OCR)
    assert out is not None, "a single flat plate on a bend drawing must still form"
    assert any(o.get("kind") == "sheet_bend" for o in (out.get("ops") or [])), out


def test_a_joined_document_is_left_alone() -> None:
    for n in (2, 3, 5):
        assert _repair_bend_to_l_profile(_ir(n), OCR) is None, n


def test_it_is_the_bodies_that_count_not_the_entities() -> None:
    """A cut is not a second part: one plate with a window is still one part."""
    ir = _ir(1)
    ir["entities"].append({"kind": "rect", "id": "win", "corner": [10.0, 10.0],
                           "width": 20.0, "height": 20.0})
    ir["ops"].append({"kind": "extrude", "profile": "win", "height": 50.0, "op": "cut"})
    assert _repair_bend_to_l_profile(ir, OCR) is not None, "a cut must not block it"


def test_an_already_formed_part_is_still_left_alone() -> None:
    ir = _ir(1)
    ir["ops"].append({"kind": "sheet_bend", "profile": "p1_plate", "angle": 90.0})
    assert _repair_bend_to_l_profile(ir, OCR) is None


def test_the_repair_declares_the_dimensions_it_fabricated() -> None:
    """A repair that announces what it changed is allowed to raise exactly that --
    `repair_verifies_better`'s own rule -- and this one announced nothing.

    Building a bend from a constraint graph FABRICATES the dimensions the drawing did
    not state, and it already says so on the metadata (`fabricated_dimensions`), which
    is what `verify` turns into `synthetic_dimension`. Declaring it is not a new claim:
    it is the same fact, said where the acceptance rule can hear it.

    MEASURED 2026-09-14 on 452-260702-100-KS-452 pages 2 and 3. The repair retired
    `bend_geometry` -- exactly the fault it was called for -- scored the same 0.65
    either way, introduced `synthetic_dimension`, declared `[]`, and was refused. Both
    folded parts shipped flat because the repair would not say what it had done.
    """
    out = _repair_bend_to_l_profile(_ir(1), OCR)
    assert out is not None
    meta = out.get("metadata") or {}
    codes = {c.get("code") for c in (out.get("clarify") or []) if isinstance(c, dict)}
    if meta.get("fabricated_dimensions"):
        assert "synthetic_dimension" in codes, out.get("clarify")
        note = next(c for c in out["clarify"] if c["code"] == "synthetic_dimension")
        assert note["message_en"].strip() and note["message_ja"].strip(), note
    else:
        assert "synthetic_dimension" not in codes, "declared a fabrication it did not make"


def test_it_is_accepted_by_the_rule_that_was_refusing_it() -> None:
    """The end-to-end point: retiring `bend_geometry` while declaring what it raised
    is what `repair_verifies_better` accepts."""
    import sys
    from pathlib import Path

    vision = Path(__file__).resolve().parents[2] / "vision"
    if str(vision) not in sys.path:
        sys.path.insert(0, str(vision))
    from factory_kernel.ir import parse_sketch_ir
    from factory_pipeline import repair_verifies_better, verify_with_reprojection

    flat = _ir(1)
    before = verify_with_reprojection(parse_sketch_ir(flat).ir, cv_page=None, ocr_text=OCR)
    assert "bend_geometry" in {i.code for i in before.issues}, before.issues

    out = _repair_bend_to_l_profile(flat, OCR)
    parsed = parse_sketch_ir(out)
    after = verify_with_reprojection(parsed.ir, cv_page=None, ocr_text=OCR)
    assert repair_verifies_better(before, after, parsed.clarify), (
        [i.code for i in after.issues], [getattr(c, "code", c) for c in (parsed.clarify or [])]
    )
    assert any(o.kind == "sheet_bend" for o in parsed.ir.ops), "and it is actually formed"
