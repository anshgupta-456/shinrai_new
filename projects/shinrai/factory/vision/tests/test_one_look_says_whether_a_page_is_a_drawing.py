"""The triage answer, and what the pipeline is allowed to do with it.

`page_triage` asks one small question per page. The verdict logic is pure and is tested
here without a model; the network call itself fails soft to ``None`` by construction.

THE CASE THAT MATTERS is a Japanese RFQ: a fax cover sheet with the part sketched
underneath it. Asked "what is this page", a model may reasonably answer `form` — and it
is right about the page and wrong about the sheet.
`document_context.form_without_drawing_geometry` records that exact mistake costing three
of thirteen gate fixtures (3d_4, 3d_4_1, 3d_3_2 — "Japanese faxed order sheets WITH THE
PART DRAWN ON THEM — went PASS/FAIL to NO-CAD in ~5s, never reaching geometry"). So a
`form` that admits a drawn, dimensioned part is a drawing.
"""
from __future__ import annotations

import pytest

pytest.importorskip("factory_kernel")

from page_triage import is_a_drawing, triage_enabled  # noqa: E402


def test_a_drawing_is_a_drawing() -> None:
    assert is_a_drawing({"kind": "drawing", "parts_drawn": 1, "has_dimensions": True})


def test_a_rough_sketch_is_still_a_drawing() -> None:
    """Print quality is not the question -- MH is a drawing whose OCR is garbage."""
    assert is_a_drawing({"kind": "drawing", "parts_drawn": 1, "has_dimensions": False})


def test_a_cover_sheet_with_the_part_on_it_is_a_drawing() -> None:
    """The three-fixture case. The model is right about the page, wrong about the sheet."""
    assert is_a_drawing({"kind": "form", "parts_drawn": 1, "has_dimensions": True})


def test_a_form_with_nothing_drawn_is_not() -> None:
    assert is_a_drawing({"kind": "form", "parts_drawn": 0, "has_dimensions": False}) is False


def test_a_form_with_a_part_but_no_dimensions_is_not() -> None:
    """A logo or a stamp is 'something drawn'. Without dimensions it is not a part."""
    assert is_a_drawing({"kind": "form", "parts_drawn": 1, "has_dimensions": False}) is False


def test_a_photo_is_not_a_drawing() -> None:
    assert is_a_drawing({"kind": "photo", "parts_drawn": 1, "has_dimensions": True}) is False


def test_an_email_printout_is_not() -> None:
    assert is_a_drawing({"kind": "other", "parts_drawn": 0, "has_dimensions": False}) is False


def test_no_answer_is_no_opinion() -> None:
    """Not False -- `None` leaves the text's verdict alone, which is how a down lane
    changes nothing."""
    assert is_a_drawing(None) is None
    assert is_a_drawing({}) is None
    assert is_a_drawing({"kind": "nonsense"}) is None


def test_a_missing_count_is_read_as_none_drawn() -> None:
    assert is_a_drawing({"kind": "form"}) is False


def test_the_lane_can_be_switched_off(monkeypatch) -> None:
    monkeypatch.setenv("FACTORY_PAGE_TRIAGE", "0")
    assert triage_enabled() is False
    monkeypatch.setenv("FACTORY_PAGE_TRIAGE", "1")
    assert triage_enabled() is True


def test_it_asks_for_one_word_not_a_drawing() -> None:
    """The size of the question is the design. A schema that admitted geometry would
    invite the model to produce something the kernel has to reject.

    Pinned as the PRINCIPLE, not as a frozen field list: this asked for exactly
    `{kind, parts_drawn, has_dimensions}` until `shape` was added, and a list would have
    read that as a violation when it is the same class of answer -- one word from a small
    enum. What must never appear is a field that can carry GEOMETRY: an array, an object,
    a coordinate, a dimension. Those belong to lanes that measure.
    """
    from page_triage import _SCHEMA

    props = _SCHEMA["properties"]
    assert _SCHEMA["additionalProperties"] is False
    for name, spec in props.items():
        assert spec["type"] in ("string", "integer", "boolean"), (name, spec)
        if spec["type"] == "string":
            assert spec.get("enum"), f"{name} is free text -- it must be a small enum"
            assert len(spec["enum"]) <= 8, f"{name} has too many answers to be one word"
    assert not {"center", "bbox", "width", "height", "diameter",
                "entities", "features", "dimensions"} & set(props), (
        "the look is being asked to measure something"
    )
    assert len(props) <= 5, "the question is growing into an extraction"


def test_the_pipeline_looks_before_it_classifies() -> None:
    import inspect

    import factory_pipeline as FP

    src = inspect.getsource(FP._run_factory_fugu_pipeline)
    assert "triage_pages_verdicts(" in src, "nothing ever looks at the pages"
    look = src.find("triage_pages_verdicts(")
    build = src.find("build_page_report(")
    assert build != -1 and look < build, (
        "the look must happen before the pages are classified"
    )
    assert "looked=" in src, "the verdict never reaches the classifier"
