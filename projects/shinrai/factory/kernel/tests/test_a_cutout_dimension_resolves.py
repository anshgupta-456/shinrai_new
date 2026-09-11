"""`inner.w` / `inner.h` / `inner.x` / `inner.y` are a rectangular cutout's own numbers.

MEASURED 2026-09-11 on a handwritten sketch: a 50 x 50 plate with a 21.2 x 21.2 window at
14.4 from each edge (角口 21.2×21.2). The model was right -- the window was cut exactly
where the sketch put it -- and the verdict was "2 outline dimension(s) name a shape that
is not a rectangle (inner.w on a ?, inner.h on a ?) ... 4 dimension(s) do not match":
the resolver's dotted-target branch looked the id up among ENTITIES, a cutout is a
FEATURE, so its four dimensions were skipped, reported `unresolved`, and counted as four
hard mismatches on a correct part.

Applied, resolved, and not a mismatch -- the three places the same lookup had to learn
that a cutout is a rectangle.
"""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.resolve import resolve
from factory_kernel.tolerance import build_tolerance_report
from factory_kernel.verify import verify_sketch_ir


def _dim(target: str, value: float, source: str = "vlm"):
    return {"type": "linear", "id": "d_" + target.replace(".", "_"), "value": value,
            "target": target, "source": source}


def _ir(dims, *, window=(14.4, 14.4, 21.2, 21.2)):
    x, y, w, h = window
    parsed = parse_sketch_ir({
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "outer", "corner": [0.0, 0.0],
                      "width": 50.0, "height": 50.0}],
        "features": [{"kind": "rect_cutout", "id": "inner", "corner": [x, y],
                      "width": w, "height": h}],
        "dimensions": dims,
        "ops": [{"kind": "extrude", "profile": "outer", "height": 1.6}],
    })
    assert parsed.ir is not None, parsed.errors
    return parsed.ir


THE_SKETCH = [_dim("outer.w", 50.0), _dim("outer.h", 50.0),
              _dim("inner.w", 21.2), _dim("inner.h", 21.2),
              _dim("inner.x", 14.4), _dim("inner.y", 14.4)]


def test_the_cutouts_own_dimensions_are_applied() -> None:
    """The feature starts wrong on purpose; the dimensions are what the sheet says."""
    ir = _ir(THE_SKETCH, window=(10.0, 10.0, 20.0, 20.0))
    cut = next(c for c in resolve(ir).cutouts if c.id == "inner")
    assert (cut.x, cut.y, cut.width, cut.height) == (14.4, 14.4, 21.2, 21.2)


def test_every_row_resolves_and_matches() -> None:
    rows = build_tolerance_report(_ir(THE_SKETCH))
    for row in rows:
        if str(row.get("target", "")).startswith("inner."):
            assert row["resolved"] is not None, row
            assert row["matched"] is True, row


def test_a_correct_window_is_neither_not_a_rect_nor_a_mismatch() -> None:
    report = verify_sketch_ir(_ir(THE_SKETCH), ocr_text="50 50 21.2 x 21.2 14.4 14.4")
    codes = [i.code for i in report.issues]
    assert "dimension_target_not_a_rect" not in codes, codes
    assert "dimension_mismatch" not in codes, codes


def test_a_wrong_window_is_still_a_mismatch_once_the_operator_says_so() -> None:
    """The lookup resolves; it does not make every number right. An operator's 25 for a
    window cut at 21.2 is applied (operator outranks the model) and the model's 21.2
    row then disagrees with it, which is the mismatch the table exists to show."""
    ir = _ir(THE_SKETCH + [_dim("inner.w", 25.0, source="operator")])
    cut = next(c for c in resolve(ir).cutouts if c.id == "inner")
    assert cut.width == 25.0
    rows = build_tolerance_report(ir)
    model_row = next(r for r in rows if r["id"] == "d_inner_w" and r.get("requested") == 21.2)
    assert model_row["matched"] is False, model_row


def test_a_zero_width_is_never_applied() -> None:
    ir = _ir([_dim("inner.w", 0.0)])
    cut = next(c for c in resolve(ir).cutouts if c.id == "inner")
    assert cut.width == 21.2
