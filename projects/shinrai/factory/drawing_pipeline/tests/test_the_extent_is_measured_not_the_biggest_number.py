"""P5 — the plate's size comes from the line that measures it, or nowhere.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`evidence/wire.py::_sized` set the outline's `width_mm` and `height_mm` by
taking EVERY bare number on the page, sorting them descending, and calling
the largest two the two axes — the longer side of the bbox getting the
bigger number. On the three-row fixture it was written against that is
right. On a real sheet it is a lottery:

    MEASURED, `143-260302-5738-NGN-HX` page 1: 293 OCR rows, of which 43
    parse as a bare number. The two largest decide the part.

It is the `guess` rank of the evidence ladder — rank 1, below the
`constraint_graph` — being written into the field that Stage 7 extrudes.
What replaces it is the same answer the rest of the pipeline already
computes: a span whose ends ARE the outline's edges names that axis
(`geometry/binding.py`), and failing that the outline's own pixels divided
by a resolved `px_per_mm`. Failing both, the extent is UNKNOWN, which the
repair ladder can act on and a silent wrong number cannot.
"""
from __future__ import annotations

import pytest

from drawing_pipeline.evidence import call


def _page(ocr, measure):
    return {"page_id": "p1", "ocr": ocr, "measure": measure}


PLATE = {"id": "outline_1", "points": ((10.0, 10.0), (90.0, 10.0), (90.0, 60.0), (10.0, 60.0))}


def _outline(pkg):
    return pkg["pages"][0]["geometry"]["outlines"][0]


# --- the guess is gone ------------------------------------------------------

def test_two_big_numbers_on_the_sheet_are_not_the_plate():
    """A drawing number and a quantity are not a width and a height."""
    pkg = call("evidence.from_measure", document_id="d", pages=(_page(
        ({"id": "o1", "text": "5738", "normalized_text": "5738"},
         {"id": "o2", "text": "260302", "normalized_text": "260302"}),
        {"outline": PLATE},
    ),))
    out = _outline(pkg)
    assert out.get("width_mm") is None
    assert out.get("height_mm") is None


def test_the_gauge_still_comes_from_the_page():
    """`t=10` is a NAMED pattern, not the biggest number. It stays."""
    pkg = call("evidence.from_measure", document_id="d", pages=(_page(
        ({"id": "o1", "text": "t=10", "normalized_text": "t=10"},),
        {"outline": PLATE},
    ),))
    assert _outline(pkg)["thickness_mm"] == 10.0


# --- the measured extent wins ----------------------------------------------

def test_a_span_across_the_outline_sets_the_width():
    extent = {"width": {"value_mm": 80.0, "role": "width", "source": "ink_span",
                        "region_id": "o1", "span_px": 80.0},
              "height": {"value_mm": 50.0, "role": "height", "source": "ink_span",
                         "region_id": "o2", "span_px": 50.0}}
    pkg = call("evidence.from_measure", document_id="d", pages=(_page(
        ({"id": "o1", "text": "80", "normalized_text": "80"},
         {"id": "o2", "text": "50", "normalized_text": "50"}),
        {"outline": PLATE, "extent": extent},
    ),))
    out = _outline(pkg)
    assert out["width_mm"] == 80.0
    assert out["height_mm"] == 50.0
    assert out["extent_source"] == "ink_span"


def test_one_axis_measured_is_one_axis_known():
    """Half an answer is not a reason to guess the other half."""
    extent = {"width": {"value_mm": 80.0, "role": "width", "source": "ink_span"}, "height": None}
    pkg = call("evidence.from_measure", document_id="d", pages=(_page(
        ({"id": "o1", "text": "80", "normalized_text": "80"},
         {"id": "o2", "text": "999", "normalized_text": "999"}),
        {"outline": PLATE, "extent": extent},
    ),))
    out = _outline(pkg)
    assert out["width_mm"] == 80.0
    assert out.get("height_mm") is None


# --- pixels and a scale are the fallback, and they are labelled -------------

def test_pixels_over_a_known_scale_give_the_extent():
    """Rank 4 `cv`, not rank 1 `guess`: the outline is 80 x 50 px and the
    page resolved 2 px/mm, so the plate is 40 x 25 mm. No number is read."""
    pkg = call("evidence.from_measure", document_id="d", pages=(_page(
        ({"id": "o1", "text": "999", "normalized_text": "999"},),
        {"outline": PLATE, "scale": {"px_per_mm": 2.0}},
    ),))
    out = _outline(pkg)
    assert out["width_mm"] == pytest.approx(40.0)
    assert out["height_mm"] == pytest.approx(25.0)
    assert out["extent_source"] == "cv"


def test_no_scale_and_no_span_is_an_unknown_extent():
    pkg = call("evidence.from_measure", document_id="d", pages=(_page(
        ({"id": "o1", "text": "999", "normalized_text": "999"},),
        {"outline": PLATE, "scale": {"px_per_mm": None}},
    ),))
    out = _outline(pkg)
    assert out.get("width_mm") is None
    assert out.get("extent_source") is None


def test_a_measured_span_outranks_the_pixels():
    extent = {"width": {"value_mm": 80.0, "role": "width", "source": "ink_span"},
              "height": {"value_mm": 50.0, "role": "height", "source": "ink_span"}}
    pkg = call("evidence.from_measure", document_id="d", pages=(_page(
        (), {"outline": PLATE, "extent": extent, "scale": {"px_per_mm": 2.0}},
    ),))
    out = _outline(pkg)
    assert out["width_mm"] == 80.0       # not 80px / 2 = 40
    assert out["extent_source"] == "ink_span"


def test_an_outline_without_points_takes_nothing_from_the_pixels():
    pkg = call("evidence.from_measure", document_id="d", pages=(_page(
        ({"id": "o1", "text": "80", "normalized_text": "80"},
         {"id": "o2", "text": "50", "normalized_text": "50"}),
        {"outline": {"id": "outline_1", "points": ()}, "scale": {"px_per_mm": 2.0}},
    ),))
    outlines = pkg["pages"][0]["geometry"]["outlines"]
    assert all(item.get("width_mm") is None for item in outlines)
