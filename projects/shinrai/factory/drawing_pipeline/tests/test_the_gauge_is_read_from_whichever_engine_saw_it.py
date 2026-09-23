"""§4 — a gauge is a number, so it is not subject to one-account-per-region.

`regions._one_account` keeps the highest-priority engine that read anything
and drops the rest. That is right for TEXT: joining two engines' accounts of
one line gave `御中 1#p cp 御中`. It is wrong for a gauge, which is a NUMBER
matched by pattern and cannot be duplicated into anything.

MEASURED on `easy_drawing_1`, both pages. The material line is
`SUS304 No1 t8`:
    paddle_en  ->  'SUS304 No1 t8'  and  't8'     GAUGE matches, 8
    paddle     ->  'ヤ0230に', '81'                 no gauge
paddle outranks paddle_en, so the settled row carried none and the plate was
extruded at the 1.0 mm fallback against a stated t8 -- a solid 8x too thin,
on a page that plainly states its gauge.
"""
from __future__ import annotations

from drawing_pipeline.evidence.wire import GAUGE, _gauge, engine_text


def test_the_pattern_reads_the_sheets_own_gauge():
    assert GAUGE.search("SUS304 No1 t8").group(1) == "8"
    assert GAUGE.search("t8").group(1) == "8"
    assert GAUGE.search("SPHC t=3.2").group(1) == "3.2"


def test_a_gauge_only_the_english_engine_saw_is_still_read():
    """Drop `engines` from `_sized` and this goes red: the settled row is
    paddle's, and paddle did not read the gauge."""
    settled = ({"text": "ヤ0230に"}, {"text": "81"})
    page = {"paddle": [{"text": "ヤ0230に"}, {"text": "81"}],
            "paddle_en": [{"text": "SUS304 No1 t8"}, {"text": "t8"}]}
    assert _gauge(settled) == {}, "the fixture must reproduce the loss"
    assert _gauge(tuple(settled) + engine_text(page))["thickness_mm"] == 8.0


def test_every_engine_is_asked_in_a_fixed_order():
    page = {"paddle": [{"text": "a"}], "paddle_en": [{"text": "b"}],
            "uocr": [{"text": "c"}]}
    assert [row["text"] for row in engine_text(page)] == ["a", "b", "c"]


def test_a_page_with_no_gauge_still_reports_none():
    """Widening where we look must not invent a thickness."""
    page = {"paddle": [{"text": "SUS304"}], "paddle_en": [{"text": "1 枚"}]}
    assert _gauge(engine_text(page)) == {}


def test_a_bare_number_is_not_a_gauge():
    """`72` is a dimension and `2026` is a year. Only a `t` makes it one."""
    assert _gauge(({"text": "72"}, {"text": "2026"}, {"text": "54"})) == {}


def _page_like_easy_drawing_1():
    """A page shaped like the real one: paddle won the material region and
    read no gauge; paddle_en read `t8`."""
    return {
        "page_id": "page-01",
        "ocr": ({"id": "r1", "text": "ヤ0230に", "bbox": (500.0, 400.0, 870.0, 435.0)},
                {"id": "r2", "text": "81", "bbox": (828.0, 397.0, 872.0, 435.0)}),
        "paddle": [{"text": "ヤ0230に"}, {"text": "81"}, {"text": "材質"}],
        "paddle_en": [{"text": "SUS304 No1 t8"}, {"text": "t8"}],
        "uocr": [],
        "measure": {"outline": {"id": "outline_1",
                                "points": ((600.0, 1170.0), (1076.0, 1170.0),
                                           (1076.0, 1530.0), (600.0, 1530.0))},
                    "scale": {"px_per_mm": 6.6}},
    }


def test_the_page_s_engine_accounts_reach_the_outline_s_thickness():
    """The wiring, not the helper: drop `engines=engine_text(page)` from
    `_adapt` and this goes red, which is the shape the real pages were in."""
    from drawing_pipeline.evidence.wire import _adapt

    outline = _adapt(_page_like_easy_drawing_1())["geometry"]["outlines"][0]
    assert outline["thickness_mm"] == 8.0


def test_the_settled_rows_alone_would_not_have_found_it():
    """Proof the fixture is the real trap and not a tautology."""
    from drawing_pipeline.evidence.wire import _adapt

    page = _page_like_easy_drawing_1()
    page["paddle_en"] = []
    outline = _adapt(page)["geometry"]["outlines"][0]
    assert "thickness_mm" not in outline


# --- the bound the widening needed -----------------------------------------

def test_a_postal_code_is_not_a_plate_thickness():
    """MEASURED on `013-260303-4586-HT` the moment the gauge read every
    engine's account: it returned 3 320 011 mm. The letterhead carries
    `〒332-0011`, PaddleOCR renders the 〒 as a Latin T, and `T3320011` is
    `t` followed by digits. A solid was extruded to it."""
    assert _gauge(({"text": "T3320011"},)) == {}


def test_an_implausible_match_does_not_hide_a_real_one():
    """The first MATCH is not the answer; the first plausible one is. The
    letterhead sits above the material row on the page."""
    rows = ({"text": "T3320011"}, {"text": "SUS304 No1 t8"})
    assert _gauge(rows)["thickness_mm"] == 8.0


def test_the_bound_is_what_a_gauge_is():
    """Sheet and plate run from foil to about 50 mm on this equipment."""
    from drawing_pipeline.evidence.wire import GAUGE_MAX_MM, GAUGE_MIN_MM

    assert _gauge(({"text": "t0.5"},))["thickness_mm"] == 0.5
    assert _gauge(({"text": "t3.2"},))["thickness_mm"] == 3.2
    assert _gauge(({"text": "t60"},)) == {}
    assert GAUGE_MIN_MM < 1.0 and 20.0 <= GAUGE_MAX_MM <= 100.0
