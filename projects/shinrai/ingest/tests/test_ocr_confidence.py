"""The OCR's own confidence reaches the quality card, so garbled handwriting is not passed off as a reading.

Measured 2026-10-12 through the real engine: the pages of a printed brochure that OCR read scored a mean item confidence of
0.957–0.971, and the pages of a handwritten 78-page lecture deck scored 0.755–0.806 — its text came back as "Heuard" for
"Reward". Every item carries that confidence, but the adapter never passed it on, so `quality.py`'s low-confidence check had
nothing to read and the Files view showed a plain "OCR" tag on text a person could not rely on. Pinned here:
  1. the adapter reports one mean confidence per page (None where OCR read nothing);
  2. the card keeps those positions, lists the weak pages and warns when the OCR'd pages are weak as a whole or a quarter of
     them are;
  3. the threshold sits between the two measured groups.
"""
from __future__ import annotations

import io
import types

import pypdfium2 as pdfium
from shinrai_ingest.adapters.liteparse_text import LiteParseTextParser
from shinrai_ingest.chunker import Chunk
from shinrai_ingest.quality import LOW_OCR, build_quality_report, stamp_ocr_confidence

LONG = "Real prose on this page that the text layer carries in full. " * 6


def _pdf(pages: int) -> bytes:
    doc = pdfium.PdfDocument.new()
    for _ in range(pages):
        doc.new_page(100, 100)
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def _item(text: str, confidence: float):
    return types.SimpleNamespace(text=text, x=10.0, y=10.0, width=80.0, height=12.0, confidence=confidence)


def _page(items: list):
    return types.SimpleNamespace(text=" ".join(i.text for i in items), text_items=items)


class Engine:
    def __init__(self, pages):
        self.pages = pages

    def parse(self, path):  # noqa: ANN001
        return types.SimpleNamespace(pages=self.pages)


def _parse(pages):
    parser = LiteParseTextParser("http://127.0.0.1:8829/ocr")
    parser._engine = lambda dpi=None: Engine(pages)  # type: ignore[method-assign]
    return parser.parse(_pdf(len(pages)), "notes.pdf")


# ── 1. the adapter reports it ────────────────────────────────────────────────
def test_the_adapter_reports_a_mean_confidence_per_ocr_page_and_none_for_a_text_page():
    doc = _parse(
        [
            _page([_item(LONG, 1.0)]),  # a page with a text layer: nothing was OCR'd
            _page([_item("Reward", 0.80), _item("agent", 0.70), _item("policy", 0.90)]),
            _page([_item(LONG, 1.0)]),
        ]
    )
    conf = doc.parser_meta["ocr_page_confidence"]
    assert conf[0] is None and conf[2] is None
    assert conf[1] == 0.8, "mean of 0.80, 0.70, 0.90"


def test_the_adapter_reports_how_many_items_each_confidence_rests_on():
    doc = _parse(
        [
            _page([_item(LONG, 1.0)]),
            _page([_item("Reward", 0.80), _item("agent", 0.70), _item("policy", 0.90)]),
        ]
    )
    assert doc.parser_meta["ocr_page_items"] == [0, 3]


def test_a_document_with_no_ocr_reports_no_confidence():
    doc = _parse([_page([_item(LONG, 1.0)]), _page([_item(LONG, 1.0)])])
    assert "ocr_page_confidence" not in doc.parser_meta
    q = build_quality_report(ocr_used=doc.ocr_used, page_count=doc.page_count, parser_meta=doc.parser_meta)
    assert "mean_confidence" not in q and "low_ocr_confidence" not in q["warnings"]


# ── 2. the card reads it, positions kept ─────────────────────────────────────
def _card(confs, items=None, **meta):
    return build_quality_report(
        ocr_used=True,
        page_count=len(confs),
        parser_meta={
            "ocr_page_confidence": confs,
            "chars_per_page": [500] * len(confs),
            **({"ocr_page_items": items} if items is not None else {}),
            **meta,
        },
    )


def test_pages_without_ocr_keep_their_place_so_the_weak_pages_are_named_correctly():
    q = _card([None, 0.78, None, 0.80])
    assert q["low_confidence_pages"] == [2, 4]
    assert q["mean_confidence"] == 0.79
    assert "low_ocr_confidence" in q["warnings"]


def test_printed_pages_that_ocr_read_are_not_flagged():
    q = _card([0.957, None, 0.971])
    assert q["low_confidence_pages"] == []
    assert q["mean_confidence"] == 0.96
    assert "low_ocr_confidence" not in q["warnings"]
    assert "ocr_used" in q["warnings"]


def test_handwriting_as_measured_is_flagged():
    q = _card([0.797, 0.755, 0.806, 0.793, 0.791])
    assert "low_ocr_confidence" in q["warnings"]
    assert q["low_confidence_pages"] == [1, 2, 3, 4, 5]


def test_the_threshold_sits_between_the_two_measured_groups():
    assert 0.806 < LOW_OCR < 0.957


def test_a_page_exactly_at_the_threshold_is_not_weak():
    q = _card([LOW_OCR, LOW_OCR])
    assert q["low_confidence_pages"] == [] and "low_ocr_confidence" not in q["warnings"]


def test_one_weak_page_among_many_good_ones_is_listed_but_does_not_condemn_the_document():
    q = _card([0.97] * 9 + [0.70])
    assert q["low_confidence_pages"] == [10]
    assert "low_ocr_confidence" not in q["warnings"]


def test_a_quarter_of_the_ocr_pages_being_weak_does_warn_even_when_the_mean_is_fine():
    q = _card([0.97, 0.97, 0.97, 0.70])
    assert q["mean_confidence"] > LOW_OCR
    assert "low_ocr_confidence" in q["warnings"]


def test_the_share_is_of_the_pages_ocr_read_not_of_the_whole_document():
    q = _card([0.70] + [None] * 30)
    assert "low_ocr_confidence" in q["warnings"], "the only OCR'd page is weak"


# ── 3. chunks carry it only where there is one ───────────────────────────────
def test_chunks_get_a_confidence_only_on_pages_ocr_read():
    chunks = [Chunk(index=0, content="a", char_start=0, char_end=1, page_start=1, page_end=1), Chunk(index=1, content="b", char_start=2, char_end=3, page_start=2, page_end=2)]
    stamp_ocr_confidence(chunks, None, parser_meta={"ocr_page_confidence": [None, 0.78]})
    assert "ocr_confidence" not in (chunks[0].meta or {})
    assert chunks[1].meta["ocr_confidence"] == 0.78


# ── 4. the verdict rests on evidence, not on how many pages happen to be sparse ──────────────────────────────────────
# Measured on the live brochure: a printed document whose graphic pages (a cover, a divider) were read at 0.85–0.89 from three or
# eleven items was flagged "low confidence" by a page-share rule, while its dense pages scored 0.96–0.97 from 30–40 items each.
def test_a_few_weak_items_on_sparse_pages_do_not_condemn_a_mostly_well_read_document():
    q = _card([0.80, 0.97, 0.78, 0.96, 0.95], items=[3, 38, 11, 30, 38])
    assert "low_ocr_confidence" not in q["warnings"]
    assert q["low_confidence_pages"] == [1, 3], "they are still listed"


def test_the_mean_is_weighted_by_the_items_each_page_rests_on():
    q = _card([0.60, 0.96], items=[2, 38])
    assert q["mean_confidence"] == 0.94, "(2*0.60 + 38*0.96) / 40"


def test_weak_pages_holding_a_quarter_of_the_items_do_warn():
    q = _card([0.97, 0.97, 0.97, 0.70], items=[30, 30, 30, 30])
    assert "low_ocr_confidence" in q["warnings"]


def test_without_item_counts_every_page_weighs_the_same():
    assert _card([0.97, 0.97, 0.97, 0.70])["warnings"] == _card([0.97, 0.97, 0.97, 0.70], items=[5, 5, 5, 5])["warnings"]
    assert "low_ocr_confidence" in _card([0.97, 0.97, 0.97, 0.70])["warnings"]


def test_handwriting_with_thousands_of_items_is_flagged():
    q = _card([0.797, 0.755, 0.806, 0.793], items=[53, 59, 29, 23])
    assert "low_ocr_confidence" in q["warnings"]


def test_a_handwritten_deck_lists_every_weak_page_so_each_can_be_read_again_by_the_vision_model():
    q = _card([0.79] * 78)
    assert q["low_confidence_pages"] == list(range(1, 79)), "all 78, not the first 64"
    assert q["low_confidence_page_count"] == 78


def test_the_card_states_the_true_number_of_weak_pages_when_the_list_is_capped():
    q = _card([0.79] * 1100)
    assert len(q["low_confidence_pages"]) == 1000, "the list is capped"
    assert q["low_confidence_page_count"] == 1100, "the count is not"
    assert "low_confidence_page_count" not in _card([0.97, 0.96])


# Measured on the live brochure: pages 1, 21 and 23 each scored 0.83 from ONE or TWO items (a caption, a logo) and were named as
# "low confidence" next to the one genuinely weak page (10: 85 items at 0.775). A score needs evidence behind it.
def test_a_page_read_from_one_or_two_items_is_not_called_weak():
    q = _card([0.84, 0.97, 0.775, 0.832, 0.826], items=[2, 36, 85, 1, 1])
    assert q["low_confidence_pages"] == [3], "only the page with real evidence"
    assert q["low_confidence_page_count"] == 1


def test_three_items_is_enough_evidence():
    assert _card([0.80, 0.97], items=[3, 40])["low_confidence_pages"] == [1]
    assert _card([0.80, 0.97], items=[2, 40])["low_confidence_pages"] == []


def test_without_item_counts_a_weak_page_still_counts():
    assert _card([0.80, 0.97])["low_confidence_pages"] == [1]
