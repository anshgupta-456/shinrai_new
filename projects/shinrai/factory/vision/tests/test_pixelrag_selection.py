import asyncio

import pixelrag_doc


def test_single_page_always_gets_native_vision():
    assert pixelrag_doc._vision_page_indices(["long form text " * 20], 1) == [0]


def test_multi_page_selection_skips_dense_cover_and_keeps_drawing_pages():
    cover = "株式会社 見積依頼 TEL FAX " * 20
    drawing = "図番 A-100 尺度 1:2 部品名称 bracket 120 mm 80 mm φ10 t=6"
    assert pixelrag_doc._vision_page_indices([cover, drawing], 2) == [1]


def test_sparse_or_empty_pages_require_native_vision():
    dense_cover = "株式会社 連絡書 TEL FAX " * 20
    assert pixelrag_doc._vision_page_indices([dense_cover, "手書 30"], 2) == [1]
    assert pixelrag_doc._vision_page_indices([dense_cover, ""], 2) == [1]


def test_pixelrag_keeps_all_pages_but_fuses_only_selected_pages(tmp_path, monkeypatch):
    pages = [tmp_path / "page-1.png", tmp_path / "page-2.png"]
    for page in pages:
        page.write_bytes(b"image")
    cover = "株式会社 見積依頼 TEL FAX " * 20
    drawing = "図番 A-100 尺度 1:2 部品名称 bracket 120 mm 80 mm φ10 t=6"
    calls: list[int] = []

    async def baseline(_source, _pages=None):
        return f"{cover}\n<PAGE>\n{drawing}"

    async def fuse(_page, _ocr, *, page_num, **_kwargs):
        calls.append(page_num)
        return f"vision page {page_num}"

    monkeypatch.setattr(pixelrag_doc, "_unlimited_ocr_baseline", baseline)
    monkeypatch.setattr(pixelrag_doc, "_fuse_one_page", fuse)

    markdown, meta = asyncio.run(
        pixelrag_doc.pixelrag_doc_markdown(tmp_path / "source.pdf", vision_pages=pages)
    )
    assert calls == [2]
    assert cover.strip() in markdown
    assert "vision page 2" in markdown
    assert meta["vision_pages"] == [2]
    assert meta["ocr_only_pages"] == [1]
    assert meta["fused_pages"] == 1
