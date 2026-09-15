"""Every page gets a verdict, including the ones the model does not use.

The pipeline models ONE part. On a multi-page RFQ it picks a page and narrows every lane
to it — correctly: handing the extractor all pages at once produced a fragmented solid
(2026-09-07, easy_drawing_1 at 51.7 % error). But that narrowing is also how a page
disappears, because nothing downstream said what the unpicked pages held.

These tests pin the difference between a page that was *considered and set aside* and a
page that was silently lost.
"""
from __future__ import annotations

import io
from pathlib import Path

from factory_kernel.page_report import (
    DRAWING_SCORE_MIN,
    build_page_report,
    read_pages,
)

# Verbatim page 1 of the customer RFQ 570-260302-4566-YK — an email printout.
EMAIL_PAGE = (
    "がねよこ 株式会社かねよし | 制作依頼 くN-RK20260227- | 1件のメッセージ | "
    "Ootomo 2026年2月27日 14:11 | To: かねよし | 株式会社 かねよし 担当者 様 | "
    "お世話になっております | 添付図面の制作お願いします | 有限会社 寺田技研 | "
    "技術設計 大友　満 | 神奈川県相模原市南区大野台 5-27-16 | tel 042-7"
)
DRAWING_PAGE = "図番 KN-RK2 尺度 1:2 | 400 x 120 | t3.2 | 2-Ø6 | 4-Ø3 | 部品名称 ブラケット"


def test_a_drawing_page_and_a_letter_are_told_apart() -> None:
    rep = build_page_report([EMAIL_PAGE, DRAWING_PAGE])
    kinds = {p.page: p.kind for p in rep.pages}
    assert kinds[2] == "drawing"
    assert kinds[1] != "drawing", "an email printout is not a drawing page"


def test_every_page_gets_an_entry() -> None:
    """The point of the record: no page is simply absent."""
    rep = build_page_report([EMAIL_PAGE, DRAWING_PAGE, "", "x"])
    assert [p.page for p in rep.pages] == [1, 2, 3, 4]


def test_a_blank_page_is_unread_not_merely_not_a_drawing() -> None:
    """Different problems, different fixes: OCR never reached it vs it is a letter."""
    rep = build_page_report(["", DRAWING_PAGE])
    assert rep.pages[0].kind == "unread"
    assert rep.unread_pages == [1]
    assert any(f.startswith("pages_unread:") for f in rep.findings)


def test_the_set_aside_drawing_pages_are_named() -> None:
    """Two drawing sheets, one modelled — the other must be reported, not dropped."""
    rep = build_page_report([DRAWING_PAGE, DRAWING_PAGE], selected_page=1)
    assert any(f == "drawing_pages_not_modelled:2" for f in rep.findings), rep.findings


def test_the_modelled_page_is_not_reported_as_lost() -> None:
    rep = build_page_report([EMAIL_PAGE, DRAWING_PAGE], selected_page=2)
    assert not any(f.startswith("drawing_pages_not_modelled") for f in rep.findings)
    assert [p.page for p in rep.pages if p.selected_for_model] == [2]


def test_a_document_with_no_drawing_page_says_so() -> None:
    rep = build_page_report([EMAIL_PAGE])
    assert "no_drawing_page_found" in rep.findings


def test_what_each_page_stated_is_recorded_not_just_its_kind() -> None:
    """A verdict without the evidence behind it is not a report."""
    rep = build_page_report([DRAWING_PAGE])
    page = rep.pages[0]
    assert page.chars > 0
    assert page.drawing_score >= DRAWING_SCORE_MIN
    assert page.linear_dims >= 1 or page.diameters >= 1


def test_it_serialises_for_the_trace_and_the_job_record() -> None:
    d = build_page_report([EMAIL_PAGE, DRAWING_PAGE], selected_page=2).to_dict()
    assert d["page_count"] == 2
    assert d["drawing_pages"] == [2]
    assert isinstance(d["findings"], list)
    assert d["pages"][1]["selected_for_model"] is True


def test_no_pages_is_not_a_crash() -> None:
    assert build_page_report([]).findings == ["page_report_empty"]


def test_reading_is_separate_from_verifying() -> None:
    """`read_pages` must not invent findings — the two steps stay distinct so a
    classification bug cannot masquerade as a coverage finding."""
    assert read_pages([EMAIL_PAGE, DRAWING_PAGE]).findings == []


# --- the wiring ---------------------------------------------------------------------
# factory_pipeline needs numpy, which this venv has not got, so the call is pinned at
# the source. This branch has already shipped one operator that was registered and
# unreachable for a whole gate run.

def _src() -> str:
    return io.open(
        Path(__file__).resolve().parents[2] / "vision" / "factory_pipeline.py",
        encoding="utf-8",
    ).read()


def test_disagreeing_pages_are_each_extracted_then_combined() -> None:
    """Picking one page left two of three parts unmodelled (Metalman 452-260702).
    The lock-to-one-page assignment stays for `/select-part`; the default is every page."""
    src = _src()
    # Anchored on the CALL, not on the `if` around it: the predicate gained a second
    # question (does one page draw several parts?) and moved inside
    # `_document_has_several_parts`, which does not change what is asserted below.
    split = src.index("pages_are_one_part(page_catalog, page_extents)")
    combine = src.index("combine_page_irs", split)
    lock = src.index("vision_images = [vision_images[chosen.page - 1]]", split)
    assert "parts_from_pages" in src[split:combine + 80]
    assert "reading all" in src[split:combine]
    assert combine < lock


def test_every_page_is_measured_not_the_first_four() -> None:
    """`[:4]` was the VLM context cap from when every page was stuffed into one
    extractor call. Extents decide whether pages are different parts; dropping
    page 5 would let a sixth part look like a view of the first four."""
    src = _src()
    # The gate now also admits a ONE-page sheet that draws several parts, so it is no
    # longer spelled `page_count > 1`; what this guards -- every page measured, not the
    # first four -- is unchanged.
    body = src[src.index("if vision_images and (page_count > 1"):src.index("extract_every_page")]
    assert "_page_extents(list(vision_images))" in body
    assert "vision_images)[:4]" not in body
    assert "enumerate(vision_images" in src


def test_the_report_is_built_before_the_narrowing() -> None:
    """Built after the narrowing it would only ever see the one surviving page."""
    src = _src()
    # The call gained the per-page LOOK (`looked=`) and then the model's part COUNT
    # (`parts_drawn=`), so it is a multi-line call now and no longer that exact string;
    # what this guards -- built before the narrowing -- is unchanged.
    built = src.index("page_report = build_page_report(")
    narrowed = src.index("vision_images = [vision_images[chosen.page - 1]]")
    assert built < narrowed


def test_the_look_happens_before_the_report() -> None:
    """A verdict that arrives after the classification cannot rescue anything."""
    src = _src()
    # `triage_pages_verdicts`, not `triage_pages`: the pipeline needs the RAW answer so
    # `parts_drawn` survives alongside the is-it-a-drawing verdict.
    assert src.index("triage_pages_verdicts(") < src.index("build_page_report(")


def test_the_report_rides_the_carrier_that_actually_reaches_the_ir() -> None:
    """It must live INSIDE `source_pages`.

    A separate key on `payload["metadata"]` was the obvious place and it reached
    nothing: measured 2026-09-11, the report was built correctly and was then absent
    from job.json entirely, because only `source_pages` is copied onto `ir.metadata`
    on every exit path.
    """
    src = _src()
    assert 'source_pages["page_report"] = page_report.to_dict()' in src
    # and on BOTH paths — the narrowing branch rebuilds payload.metadata from scratch
    assert src.count('source_pages["page_report"] = page_report.to_dict()') >= 2
    assert '"source_pages": source_pages,' in src


def test_it_is_re_verified_against_the_page_actually_modelled() -> None:
    assert "selected_page=chosen.page" in _src()


# --- per-page text: the field-name mismatch that made every page identical ---------

def test_page_texts_reads_the_ingest_contract_spelling() -> None:
    """`/ingest` emits `content` + `page_number`; the direct-OCR rescue emits `text` +
    `page`. Reading only the second pair skipped EVERY ingest region, so `by_page`
    stayed empty and the whole document was handed back once per page — measured
    2026-09-11 on a 9-page RFQ: nine pages, 13806 chars each, byte identical."""
    src = _src()
    body = src[src.index("def _page_texts(payload"):src.index("def _document_read_pages")]
    assert 'r.get("content")' in body and 'r.get("text")' in body
    assert 'r.get("page_number")' in body and 'r.get("page")' in body


# --- an order form does not skip CAD -----------------------------------------------

def test_an_order_form_does_not_stop_the_job() -> None:
    """A sheet the detector would call form-only still goes on to Pipeline A / Qwen.

    MEASURED 2026-09-11: 162-260701-940-BIN, a 注文 sheet with a HAND-DRAWN part,
    was stopped at `form_only_no_drawing` and never shown to the model. That stop
    is gone — OCR-sparse / Pipeline A / VLM own the next steps.
    """
    src = _src()
    mech = src.index("StageId.MECHANICAL_UNDERSTANDING")
    assert "form_only_no_drawing" not in src[mech:]
    assert "order_form_clarify_stub" not in src
    assert "form_without_drawing_geometry" not in src
    assert "form_only_recheck" not in src


def test_the_enrich_lane_is_defined_before_mechanical_understanding() -> None:
    """A NameError here would make every sparse-OCR enrich fail instead of one."""
    src = _src()
    assert src.index("async def _enrich_doc_lane(") < src.index(
        "with rec.stage(StageId.MECHANICAL_UNDERSTANDING)"
    )
