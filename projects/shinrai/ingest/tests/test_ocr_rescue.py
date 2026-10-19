"""A page the OCR pass left empty is read again, one at a time — and the OCR pass no longer floods its own server.

Measured 2026-10-11 on a 25-page placement brochure: pages 11 and 12 hold the batch statistics (283 candidates, 133 / 115 /
35 students per branch) as chart IMAGES, and the library's own text layer holds only their titles (24 characters). The
sidecar's LiteParse sends OCR requests with `num_workers` = CPU cores - 1 (15 here); the OCR server serializes pages, so most
requests timed out and LiteParse dropped those pages silently — pages 11, 12 and 15 came back as a title, the index never
saw the statistics, and the Files view said "low-confidence OCR" about a document whose OCR was never allowed to finish. Run
through one or two workers the same engine read every page. Two fixes, both pinned here:
  1. OCR concurrency is explicit (SHINRAI_INGEST_OCR_WORKERS, default 1), not "all the cores";
  2. a page that is still almost empty after the pass is read again on its own (a rescue pass, bounded, fail-soft), so a
     dropped page costs a retry, not the page.
"""
from __future__ import annotations

import os
import types

import pypdfium2 as pdfium
import pytest
from shinrai_ingest.adapters import liteparse_text as lt
from shinrai_ingest.adapters.liteparse_text import LiteParseTextParser
from shinrai_ingest.quality import build_quality_report

PAGES = 6
LONG = "Real prose on this page that the text layer carries in full. " * 6  # well over 150 characters


def _pdf(pages: int = PAGES) -> bytes:
    """A blank PDF whose page k has width 100 + k, so a fake engine can tell which original page it was handed."""
    doc = pdfium.PdfDocument.new()
    for k in range(pages):
        doc.new_page(100 + k, 100)
    import io

    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def _original_pages(path) -> list[int]:
    doc = pdfium.PdfDocument(str(path))
    try:
        return [int(round(doc[i].get_size()[0])) - 100 for i in range(len(doc))]
    finally:
        doc.close()


def _item(text: str, confidence: float | None = None):
    return types.SimpleNamespace(text=text, x=10.0, y=10.0, width=80.0, height=12.0, confidence=confidence)


def _page(text: str, ocr: bool = False):
    return types.SimpleNamespace(text=text, text_items=[_item(text, 0.97 if ocr else 1.0)] if text else [])


class FloodedEngine:
    """The library as it behaves under a flood: handed the WHOLE document it reads the pages in `dropped` as their title
    only; handed a single page it OCRs it properly. `calls` records every parse (the original page numbers it received)."""

    def __init__(self, dropped: set[int], unreachable_on_rescue: bool = False, rescue_text=None):
        self.dropped = dropped
        self.calls: list[list[int]] = []
        self.unreachable_on_rescue = unreachable_on_rescue
        self.rescue_text = rescue_text or (lambda k: f"RESCUED-{k} chart labels and figures read by OCR.")

    def parse(self, path):  # noqa: ANN001
        originals = _original_pages(path)
        self.calls.append(originals)
        if len(originals) == 1 and self.unreachable_on_rescue and self.dropped:
            raise RuntimeError("OCR failed: OCR failed for all 1 page(s): error sending request: connection refused")
        pages = []
        for k in originals:
            if k in self.dropped and len(originals) > 1:
                pages.append(_page(f"Title of page {k}"))
            elif k in self.dropped:
                text = self.rescue_text(k)
                pages.append(_page(text, ocr=True) if text else _page(""))
            else:
                pages.append(_page(f"Page {k}. {LONG}"))
        return types.SimpleNamespace(pages=pages)


def _parser(engine: FloodedEngine, url: str | None = "http://127.0.0.1:8829/ocr") -> LiteParseTextParser:
    parser = LiteParseTextParser(url)
    parser._engine = lambda dpi=None: engine  # type: ignore[method-assign]
    return parser


def test_pages_the_pass_dropped_are_read_again_one_at_a_time():
    engine = FloodedEngine(dropped={2, 4})
    doc = _parser(engine).parse(_pdf(), "brochure.pdf")
    assert "RESCUED-2" in doc.text and "RESCUED-4" in doc.text
    assert "Title of page 2" not in doc.text, "the rescued reading replaces the empty one, it is not stacked on it"
    assert doc.parser_meta["rescued_pages"] == [3, 5], "1-based page numbers, for the quality report and the logs"
    assert doc.ocr_used is True
    assert [len(c) for c in engine.calls] == [PAGES, 1, 1], "one pass over the document, then one call per dropped page"
    assert [c[0] for c in engine.calls[1:]] == [2, 4]


def test_a_page_with_a_text_layer_is_never_read_again():
    engine = FloodedEngine(dropped=set())
    doc = _parser(engine).parse(_pdf(), "report.pdf")
    assert len(engine.calls) == 1
    assert doc.parser_meta.get("rescued_pages", []) == []
    assert "Page 5." in doc.text


def test_a_short_page_that_ocr_already_read_is_not_read_again():
    """OCR ran and found a few words (a divider slide, a caption): that is a reading, not a dropped page."""

    class Engine(FloodedEngine):
        def parse(self, path):  # noqa: ANN001
            self.calls.append(_original_pages(path))
            return types.SimpleNamespace(pages=[_page(f"Page {k}. {LONG}") if k else _page("Part Two", ocr=True) for k in self.calls[-1]])

    engine = Engine(dropped=set())
    _parser(engine).parse(_pdf(3), "divider.pdf")
    assert len(engine.calls) == 1


def test_the_page_segments_still_add_up_after_a_rescue():
    doc = _parser(FloodedEngine(dropped={1})).parse(_pdf(3), "d.pdf")
    pages = [s for s in doc.segments if s.kind == "page"]
    assert len(pages) == 3
    assert lt.PAGE_JOIN.join(doc.text[s.char_start : s.char_end] for s in pages) == doc.text
    assert "RESCUED-1" in doc.text[pages[1].char_start : pages[1].char_end]
    assert any(r.page_number == 2 and "RESCUED-1" in r.content for r in doc.layout_regions), "a rescued page has regions too"


def test_a_rescue_that_finds_nothing_leaves_the_page_as_it_was():
    engine = FloodedEngine(dropped={2}, rescue_text=lambda k: "")
    doc = _parser(engine).parse(_pdf(), "blank.pdf")
    assert "Title of page 2" in doc.text
    assert doc.parser_meta.get("rescued_pages", []) == []


def test_an_ocr_server_that_goes_away_mid_rescue_ends_the_rescue_not_the_document(monkeypatch):
    engine = FloodedEngine(dropped={1, 2, 3}, unreachable_on_rescue=True)
    doc = _parser(engine).parse(_pdf(), "outage.pdf")
    assert "Title of page 1" in doc.text, "the document still comes back with what the first pass read"
    assert len(engine.calls) == 2, "one rescue attempt, then it stops: a dead server is not asked three times"
    assert doc.parser_meta.get("rescued_pages", []) == []


def test_the_rescue_is_bounded(monkeypatch):
    monkeypatch.setattr(lt, "OCR_RESCUE_MAX_PAGES", 2)
    engine = FloodedEngine(dropped={0, 1, 2, 3, 4})
    doc = _parser(engine).parse(_pdf(), "many.pdf")
    assert len(engine.calls) == 1 + 2
    assert doc.parser_meta["rescued_pages"] == [1, 2]


def test_the_rescue_has_a_wall_clock_budget(monkeypatch):
    monkeypatch.setattr(lt, "OCR_RESCUE_BUDGET_S", 0.0)
    engine = FloodedEngine(dropped={1, 2})
    doc = _parser(engine).parse(_pdf(), "slow.pdf")
    assert len(engine.calls) == 1
    assert doc.parser_meta.get("rescued_pages", []) == []


def test_without_an_ocr_server_there_is_nothing_to_rescue_with():
    engine = FloodedEngine(dropped={1})
    doc = _parser(engine, url=None).parse(_pdf(), "native.pdf")
    assert len(engine.calls) == 1
    assert "Title of page 1" in doc.text


@pytest.mark.parametrize("setting", [0, -1, -5])
def test_the_rescue_can_be_switched_off(monkeypatch, setting):
    """0 switches it off; a negative number must not mean "all but the last page" (a slice would)."""
    monkeypatch.setattr(lt, "OCR_RESCUE_MAX_PAGES", setting)
    engine = FloodedEngine(dropped={1, 2, 3})
    _parser(engine).parse(_pdf(), "off.pdf")
    assert len(engine.calls) == 1


# ── the flood itself ────────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def library_kwargs(monkeypatch):
    seen: dict = {}

    class Recorder:
        def __init__(self, **kwargs):
            seen.update(kwargs)

    monkeypatch.setattr(lt, "LiteParse", Recorder)
    return seen


def test_ocr_concurrency_is_explicit_not_every_core(library_kwargs):
    LiteParseTextParser("http://127.0.0.1:8829/ocr")._engine()
    assert library_kwargs["num_workers"] == 1, (
        "each OCR process reads one page at a time; more pages in flight than OCR processes only queue, time out and are dropped "
        "(measured: 2 workers x 3 documents lost 33 of 45 pages on first pass, 1 worker lost none)"
    )


def test_ocr_concurrency_follows_the_environment(library_kwargs, monkeypatch):
    monkeypatch.setattr(lt, "OCR_WORKERS", 3)
    LiteParseTextParser("http://127.0.0.1:8829/ocr")._engine()
    assert library_kwargs["num_workers"] == 3


def test_a_bad_worker_setting_falls_back_to_the_default(monkeypatch):
    for bad in ("many", "0", "-3", ""):
        monkeypatch.setenv("SHINRAI_INGEST_OCR_WORKERS", bad)
        assert lt._env_positive_int("SHINRAI_INGEST_OCR_WORKERS", 2) == 2
    monkeypatch.setenv("SHINRAI_INGEST_OCR_WORKERS", "4")
    assert lt._env_positive_int("SHINRAI_INGEST_OCR_WORKERS", 2) == 4


def test_no_workers_are_set_when_there_is_no_ocr(library_kwargs):
    LiteParseTextParser(None)._engine()
    assert "num_workers" not in library_kwargs


# ── what the quality card says ─────────────────────────────────────────────────────────────────────────────────────────


def test_a_document_read_while_ocr_was_down_says_so():
    q = build_quality_report(ocr_used=False, page_count=2, parser_meta={"chars_per_page": [900, 24], "image_pages": [2], "ocr_unavailable": True})
    assert q["ocr_unavailable"] is True
    assert "ocr_unavailable" in q["warnings"]
    assert q["empty_pages"] == [2]


def test_a_rescued_page_is_listed_so_the_log_and_the_card_agree():
    q = build_quality_report(ocr_used=True, page_count=3, parser_meta={"chars_per_page": [900, 800, 900], "rescued_pages": [2]})
    assert q["rescued_pages"] == [2]
    assert q["empty_pages"] == []


def test_a_normal_card_is_unchanged():
    q = build_quality_report(ocr_used=False, page_count=1, parser_meta={"chars_per_page": [900]})
    assert "ocr_unavailable" not in q and "rescued_pages" not in q
    assert q["warnings"] == []
