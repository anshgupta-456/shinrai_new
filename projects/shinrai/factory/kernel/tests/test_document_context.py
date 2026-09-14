"""Unit tests for manufacturing document context parsing."""
from factory_kernel.document_context import (
    form_without_drawing_geometry,
    infer_doc_kind,
    parse_document_context,
    score_page_for_drawing,
    tier_from_path,
)


def test_tier_from_path():
    assert tier_from_path("/AIテストデータ/簡単/foo.pdf") == "easy"
    assert tier_from_path("/普通/bar.pdf") == "standard"
    assert tier_from_path("/複雑/baz.pdf") == "complex"


def test_quote_request_context():
    text = """
    部品見積依頼書
    品名: 25A 自動弁用フランジ板
    材質: SUS304 No.1
    t8
    数量: 1
    客先名: アサヒプリテック
    注意事項: 角部はバリ取りの事
    80  62  φ12  4-M8
    """
    ctx = parse_document_context(text, source_path="/簡単/x.pdf")
    assert ctx.tier == "easy"
    assert ctx.doc_kind in ("quote_request", "mixed")
    assert "SUS304" in ctx.material
    assert ctx.thickness_mm == 8.0
    assert ctx.quantity == 1
    assert "フランジ" in ctx.part_name or "25A" in ctx.part_name


def test_sphc_gauge_in_document_context():
    ctx = parse_document_context("図面名称 ホッパー\n材質: SPHC 3.2t\nOverall Height: 340")
    assert ctx.thickness_mm == 3.2
    assert "SPHC" in ctx.material



def test_order_form_kind():
    text = "連絡書 注文 SUS304 t=1 150 90 φ25.4"
    assert infer_doc_kind(text) == "order_form"


def test_drawing_page_scores_higher():
    form = "株式会社テスト TEL 03-1234 部品見積依頼書 客先名"
    drawing = "図番 FC-001 部品名称 カバー φ6.5 M5 t1.6 300 395 R27 C40"
    assert score_page_for_drawing(drawing) > score_page_for_drawing(form)


def test_form_without_drawing_geometry():
    form_only = "株式会社テスト TEL 03-1234 部品見積依頼書 客先名 アサヒ"
    drawing_form = "部品見積依頼書 図番 FC-001 φ6.5 M5 t1.6 300 395 R27 C40"
    assert form_without_drawing_geometry(form_only) is True
    assert form_without_drawing_geometry(drawing_form) is False


def test_a_mail_sheet_cut_plate_is_not_a_cover_letter():
    """A fax cover with the part drawn on it says 切板 / 穴は / L曲げ. Those words
    are the drawing. Filing the page as an order form discarded the plates
    (Metalman FAX 452-260702 page 1, 2026-09-13)."""
    text = (
        "MAIL SHEET 株式会社メタルマン TEL:048-299-3396 FAX:048-299-3397 "
        "発注 KEYTEC t3.2 切板 (ミガキ) 穴は 13φ"
    )
    assert form_without_drawing_geometry(text) is False
