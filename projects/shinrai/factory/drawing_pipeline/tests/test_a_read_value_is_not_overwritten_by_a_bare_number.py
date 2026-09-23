"""§11 — a dimension may FILL a param; only a declared one may OVERRIDE.

`ir/represent._with_links` merged linked dimensions OVER a feature's params,
so any dimension naming a role replaced what the ink and the OCR had already
established.

MEASURED on `easy_drawing_1`: the sheet states `t8` in its material row,
`wire._gauge` reads 8.0, and the package carries it through assemble,
interpret and bind intact -- then a dimension with `role: thickness,
value_mm: 10.0, value_source: null`, whose only `linked_ocr` is the FAX
HEADER region (`2026年 2月28日 10時52分`, where the 10 is `10時`), overwrote it.
Both pages shipped a solid extruded at 10 mm against a stated 8.

`value_source` is not decoration; `bind/resolve._read_value` says so in those
words. A magnitude with no declared provenance is a number something
produced, not one it read.
"""
from __future__ import annotations

from drawing_pipeline.evidence.wire import _outline_seed
from drawing_pipeline.ir.represent import _with_links


def _feat(**params):
    return {"id": "f1", "feature_type": "outline", "geometry_refs": ("o1",),
            "params": params}


def _dim(value, role, source=None):
    return {"id": "d1", "geometry_refs": ("o1",), "role": role,
            "value_mm": value, "value_source": source}


def test_a_bare_number_cannot_overwrite_a_measured_gauge():
    out = _with_links(_feat(thickness_mm=8.0), [_dim(10.0, "thickness")])
    assert out["params"]["thickness_mm"] == 8.0


def test_a_bare_number_still_fills_a_param_nothing_measured():
    out = _with_links(_feat(width_mm=72.0), [_dim(10.0, "thickness")])
    assert out["params"]["thickness_mm"] == 10.0


def test_a_reader_that_says_where_its_value_came_from_may_correct_it():
    """"Prefer the reader's role" still holds -- but only for a reading that
    declares itself one."""
    out = _with_links(_feat(thickness_mm=8.0),
                      [_dim(3.2, "thickness", source="read")])
    assert out["params"]["thickness_mm"] == 3.2


def test_the_dimension_is_still_linked_either_way():
    out = _with_links(_feat(thickness_mm=8.0), [_dim(10.0, "thickness")])
    assert out["linked_dimensions"] == ("d1",)


# --- the id collision the precedence change exposed -------------------------

def test_each_page_s_seeded_outline_has_its_own_id():
    """`provenance.index` keys rows by id with `setdefault`, so a constant
    `outline_1` meant page 1's outline shadowed every later page's and each
    page's outline FEATURE read page 1's width, height and thickness.

    MEASURED: `easy_drawing_1` page 1 is an 80 x 80 plate and page 2 is
    72 x 54, and both carried 80.0 x 60.1 until the ids were page-scoped."""
    measured = {"outline": {"points": ((0.0, 0.0), (10.0, 0.0), (10.0, 5.0))}}
    first = _outline_seed(measured, "page-01")[0]["id"]
    second = _outline_seed(measured, "page-02")[0]["id"]
    assert first != second


def test_an_outline_that_already_has_an_id_keeps_it():
    measured = {"outline": {"id": "given", "points": ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0))}}
    assert _outline_seed(measured, "page-01")[0]["id"] == "given"
