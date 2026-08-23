"""Unlimited-OCR reads page images, so a PDF must fall back to its pages.

The deployed service answers 200 with an empty markdown for a PDF instead of
an error, which made the verbatim-OCR lane a silent no-op on every PDF upload:
`hybrid_doc_markdown` returned None even though the job had already rendered
page PNGs the same service reads fine.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import factory_ocr


def _pdf_and_pages(tmp_path: Path) -> tuple[Path, list[Path]]:
    pdf = tmp_path / "drawing.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    pages = [tmp_path / "drawing-page1.png", tmp_path / "drawing-page2.png"]
    for page in pages:
        page.write_bytes(b"image")
    return pdf, pages


def _stub_parse(monkeypatch, answers: dict[str, str | None], seen: list[str]):
    async def one(_client, path: Path):
        seen.append(path.name)
        return answers.get(path.name)

    monkeypatch.setattr(factory_ocr, "UNLIMITED_OCR_URL", "http://ocr.invalid")
    monkeypatch.setattr(factory_ocr, "_unlimited_ocr_one", one)


def test_pdf_returning_empty_markdown_falls_back_to_rendered_pages(tmp_path, monkeypatch):
    pdf, pages = _pdf_and_pages(tmp_path)
    seen: list[str] = []
    _stub_parse(
        monkeypatch,
        {
            pdf.name: None,  # the service's empty-markdown answer
            pages[0].name: "<PAGE>\n2X3-ø6  ø90",
            pages[1].name: "<PAGE>\nA-A (1:1)",
        },
        seen,
    )

    markdown = asyncio.run(factory_ocr.unlimited_ocr_markdown(pdf, vision_pages=pages))

    assert markdown is not None
    assert "2X3-ø6" in markdown and "A-A (1:1)" in markdown
    assert factory_ocr.markdown_page_count(markdown) == 2
    assert seen == [pdf.name, pages[0].name, pages[1].name]


def test_document_that_parses_directly_never_reads_the_pages(tmp_path, monkeypatch):
    pdf, pages = _pdf_and_pages(tmp_path)
    seen: list[str] = []
    _stub_parse(monkeypatch, {pdf.name: "<PAGE>\nwhole document"}, seen)

    markdown = asyncio.run(factory_ocr.unlimited_ocr_markdown(pdf, vision_pages=pages))

    assert markdown == "<PAGE>\nwhole document"
    assert seen == [pdf.name]


def test_no_page_yields_text_stays_none(tmp_path, monkeypatch):
    pdf, pages = _pdf_and_pages(tmp_path)
    seen: list[str] = []
    _stub_parse(monkeypatch, {}, seen)

    assert asyncio.run(factory_ocr.unlimited_ocr_markdown(pdf, vision_pages=pages)) is None


def test_single_image_upload_is_not_re_read_as_its_own_page(tmp_path, monkeypatch):
    png = tmp_path / "sketch.png"
    png.write_bytes(b"image")
    seen: list[str] = []
    _stub_parse(monkeypatch, {}, seen)

    assert asyncio.run(factory_ocr.unlimited_ocr_markdown(png, vision_pages=[png])) is None
    assert seen == [png.name]


def test_stitch_gives_every_page_exactly_one_marker():
    stitched = factory_ocr.stitch_ocr_pages(["<PAGE>\nfirst", "second", None, "   "])
    assert stitched == "<PAGE>\nfirst\n<PAGE>\nsecond"
    assert factory_ocr.markdown_page_count(stitched) == 2


def test_hybrid_unlimited_ocr_lane_passes_the_pages_through(tmp_path, monkeypatch):
    pdf, pages = _pdf_and_pages(tmp_path)
    seen: list[str] = []
    _stub_parse(monkeypatch, {pages[0].name: "<PAGE>\nfrom the page"}, seen)
    monkeypatch.setattr(factory_ocr, "DOC_LANE", "unlimited-ocr")

    markdown, lane = asyncio.run(factory_ocr.hybrid_doc_markdown(pdf, vision_pages=pages))

    assert lane == "unlimited-ocr"
    assert markdown == "<PAGE>\nfrom the page"
