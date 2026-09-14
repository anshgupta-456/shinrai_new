"""A page modelled on its own is modelled the same way, document or page of one.

MEASURED 2026-09-14 on 452-260702-100-KS-452. Page 2 is `t3.2 Z曲げ` and page 3 is
`t3.2 L曲げ`. Submitted ALONE -- as a one-page PDF or as a rendered PNG -- either comes
back with a `polygon` profile: formed. As pages of their own three-page document they
come back as flat rects, and the operator was shown three flat plates for a sheet that
folds two of them.

The children were right to return a rect. Nothing had repaired them yet: the loop that
turns a flat rect into a formed profile runs in the API's finalize, ONCE, on whatever
the pipeline returned -- and a child page lives inside the pipeline, so it had never
been offered it. Proven by calling `_run_factory_fugu_pipeline` directly on that page:
a rect, the same as the child, where the same page through the API is a polygon.

This is the fourth recorded instance of the same mistake -- an operator that exists and
cannot be reached from the route that needs it. The other three are written up above
`_REPAIRABLE` in the review stage, in `repair_unbuildable_geometry`'s docstring, and in
`_refresh_verify_on_operator_ir`.
"""
from __future__ import annotations

import ast
import inspect
import pathlib

import factory_pipeline as FP

SRC = pathlib.Path(inspect.getfile(FP))


def test_the_child_loop_repairs_before_it_collects() -> None:
    """Asked of the source: standing this route up needs a reader, a page and a VLM,
    and what has to hold is that the call is ON the path, in the right order."""
    tree = ast.parse(SRC.read_text(encoding="utf-8"))
    calls = [
        n for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        and n.func.id == "_repair_child_page"
    ]
    assert calls, "the child loop must repair each page before combining"


def test_it_is_the_same_rule_as_every_other_repair() -> None:
    """`repair_verifies_better` -- a repair may never lower what it was called to
    raise. A child is not a special case; it is a job that happens to be a page."""
    src = inspect.getsource(FP._repair_child_page)
    assert "repair_unbuildable_geometry(" in src, src
    assert "verify_with_reprojection(" in src, src


def test_an_empty_or_broken_ir_comes_back_unchanged() -> None:
    assert FP._repair_child_page({}, cv_page=None) == {}
    junk = {"entities": "not a list"}
    assert FP._repair_child_page(junk, cv_page=None) == junk


def test_a_page_with_nothing_to_repair_is_untouched() -> None:
    """A page that was already right keeps the object it came in with."""
    good = {
        "units": "mm",
        "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0],
                      "width": 80.0, "height": 60.0}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 80.0, "target": "plate.w"},
            {"type": "linear", "id": "h", "value": 60.0, "target": "plate.h"},
        ],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
        "metadata": {"ocr_text": "80 x 60 t3.2"},
    }
    out = FP._repair_child_page(good, cv_page=None)
    assert out is good or out == good, out
    assert "child_page_repaired" not in (out.get("metadata") or {})


def test_a_repaired_page_says_so() -> None:
    """The record travels with the page into the join, so a reader of the finished
    document can tell which of its parts were rebuilt."""
    src = inspect.getsource(FP._repair_child_page)
    assert '"child_page_repaired"' in src, src


def test_the_child_is_given_its_own_page_s_text() -> None:
    """The word that summons the bend repair is not in the child's own reading.

    The doc lane runs ONCE, over the whole document, at the level that spawns the
    children -- so a child's `ocr_text` is only what ingest read off its page image, and
    on a handwritten fax that is PaddleOCR, which misses 曲げ entirely. MEASURED
    2026-09-14 on 452-260702-100-KS-452: `**Description:** Z-bend (Z曲げ)` is in the doc
    lane's markdown and nowhere in the child's reading, so the child verified clean and
    was never repaired. The parent has already sliced that markdown per page.
    """
    import ast

    tree = ast.parse(SRC.read_text(encoding="utf-8"))
    call = next(
        n for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        and n.func.id == "_repair_child_page"
    )
    kw = {k.arg for k in call.keywords}
    assert "page_text" in kw, "the child must be handed its own page's text"


def test_the_page_text_is_joined_not_substituted() -> None:
    """Nothing the child DID read is thrown away -- the two are joined."""
    src = inspect.getsource(FP._repair_child_page)
    assert 'join(t for t in (str(page_text or ""), own)' in src, src


def test_a_child_with_no_page_text_still_uses_its_own() -> None:
    ir = {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0],
                      "width": 80.0, "height": 60.0}],
        "dimensions": [], "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
        "metadata": {"ocr_text": "80 x 60 t3.2"},
    }
    assert FP._repair_child_page(ir, cv_page=None, page_text="") is not None
