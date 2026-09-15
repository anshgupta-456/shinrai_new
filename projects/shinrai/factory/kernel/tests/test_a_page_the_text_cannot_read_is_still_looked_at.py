"""Whether a page is a drawing is decided by OCR text that sometimes cannot be read.

`score_page_for_drawing` scores the PaddleOCR text. On a clean sheet that is right and
free. On a bad fax it is the single decision that throws the job away:

MEASURED on 590-260625-9253-MH. PaddleOCR returns 217 characters of garbage —
`HOT材5七`, `26一ü6一25 09:5T`, not one φ — so `drawing_score` is 0.0, the page is
classified `document`, `selected_for_model` stays False, and NO GEOMETRY IS EVER BUILT.
That is why MH swings 0.0–1.0 across identical runs and has never produced a hole: the
pipeline is not reading it badly, it is never reading it at all.

A model that can LOOK at the page answers this in one cheap question. So the text keeps
its verdict and the model is allowed to overturn ONE direction of it.

UPGRADE ONLY, and the asymmetry is the whole point. Calling a drawing a document
DISCARDS THE PART — nothing downstream ever sees it. Calling a cover sheet a drawing
costs one wasted extraction that the later lanes will find nothing in. So a page the TEXT
called a drawing stays a drawing whatever the model says, and a page the text dismissed
can be rescued. The same reasoning `form_without_drawing_geometry` already carries in its
own docstring: "the costs here are not symmetric, and the gate is written for that".

A model that abstains (`None`) changes nothing, so a lane that is down leaves the
behaviour exactly as it was before this existed.
"""
from __future__ import annotations

from factory_kernel.page_report import build_page_report, read_pages

#: MH's page as PaddleOCR renders it: garbage, no dimensions, no diameters.
UNREADABLE = "26一ü6一25 09:5T 筑先 汎高庄工業章材部 TEL穂坂 HOT材5七 50枚 ソ3-27058 で IHL"
DRAWING = "図番 KN-RK2 尺度 1:2 | 400 x 120 | t3.2 | 2-Ø6 | 4-Ø3 | 部品名称 ブラケット"
LETTER = (
    "株式会社かねよし | 制作依頼 | お世話になっております | 添付図面の制作お願いします | "
    "有限会社 寺田技研 | 神奈川県相模原市南区大野台 5-27-16 | tel 042-7"
)


def test_the_text_alone_still_dismisses_the_fax() -> None:
    """The behaviour this exists to fix, pinned so the fix is visible."""
    rep = read_pages([UNREADABLE])
    assert rep.pages[0].kind != "drawing"


def test_a_model_that_looked_rescues_it() -> None:
    rep = read_pages([UNREADABLE], looked={1: True})
    assert rep.pages[0].kind == "drawing"
    assert rep.pages[0].kind_source == "looked", rep.pages[0]


def test_the_model_may_not_take_a_drawing_away() -> None:
    """UPGRADE ONLY. Calling a drawing a document discards the part; calling a cover
    sheet a drawing costs one wasted extraction."""
    rep = read_pages([DRAWING], looked={1: False})
    assert rep.pages[0].kind == "drawing"
    assert rep.pages[0].kind_source == "text"


def test_a_letter_the_model_also_dismisses_stays_a_document() -> None:
    rep = read_pages([LETTER], looked={1: False})
    assert rep.pages[0].kind != "drawing"


def test_an_abstaining_model_changes_nothing() -> None:
    """A lane that is down must leave every verdict exactly as it was."""
    pages = [UNREADABLE, DRAWING, LETTER]
    before = [p.kind for p in read_pages(pages).pages]
    for looked in (None, {}, {1: None, 2: None, 3: None}):
        after = [p.kind for p in read_pages(pages, looked=looked).pages]
        assert after == before, looked


def test_an_unread_page_can_be_rescued_too() -> None:
    """A page OCR returned nothing for is the strongest case for looking at it."""
    rep = read_pages([""], looked={1: True})
    assert rep.pages[0].kind == "drawing"


def test_a_rescued_page_is_reported_as_a_drawing_page() -> None:
    """The finding matters: `no_drawing_page_found` is what stops the job."""
    rep = build_page_report([UNREADABLE], looked={1: True})
    assert "no_drawing_page_found" not in rep.findings
    assert rep.to_dict()["drawing_pages"] == [1]


def test_without_the_look_the_job_still_reports_no_drawing() -> None:
    rep = build_page_report([UNREADABLE])
    assert "no_drawing_page_found" in rep.findings


def test_the_verdict_says_where_it_came_from() -> None:
    """A rescued page and a page the text read are different facts about a document,
    and the operator record has to keep them apart."""
    rep = build_page_report([UNREADABLE, DRAWING], looked={1: True})
    assert [p["kind_source"] for p in rep.to_dict()["pages"]] == ["looked", "text"]
