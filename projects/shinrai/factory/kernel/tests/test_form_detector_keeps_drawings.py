"""A faxed order sheet with the part drawn on it is a drawing, not a cover sheet.

MEASURED 2026-09-09 on the Phase-0 box. Repairing the OCR lane switched
`form_without_drawing_geometry` on for the first time — with no text it could never fire —
and it immediately cost three of the thirteen gate fixtures, which went to NO-CAD in ~5s
without ever reaching geometry. `3d_4` had been PASSING.

The texts below are the real OCR, taken from each job's trace. They are poor faxes: the
title-block words are destroyed (3d_3_2's 図番 arrives as 蒲番) while a single 注文/発注
survives, and the digits arrive garbled and unitless so `_DIM_DENSITY` matches nothing and
every page scores 0.0. What survives is the manufacturing vocabulary spread through the
drawing body — 三角法, 穴公差, 板厚, ガス溶断 — which is what the gate now reads.
"""
from __future__ import annotations

from factory_kernel.document_context import (
    form_without_drawing_geometry,
    infer_doc_kind,
)

# --- the three fixtures the detector threw away, verbatim from their traces -------------

OCR_3D_4 = (
    "2026年 6月24日 17時23分  須賀電機 (株)        No.  1393 Ｐ.   172\n"
    "    注文書                             ´26 年ó 月2十日\n"
    "株かねな。      御中                   川口市上青木１－１２－３1\n"
    "下記の通り注文しますので 納期回答をお願いします        ＦＡＸ  Ｕ４８－２５５－３２２８\n"
    "注文番号     60148     希望納期     7/ト降    回答納期\n"
    "32      板厚                      ＋×20枚\n    穴"
)

OCR_3D_4_1 = (
    "2026年 6月24日 17時23分  須賀電機 (株)         No. 1393   Ｐ.  272\n"
    "    注文書                              ´26年6     月2＋日\n"
    "㈱かねよし      御中                    川口市上青木１－1２－３1\n"
    "注文番号     50/50     希望納期     6726     回答納期\n"
    "刀断方法(全て）：ガス溶断      にて\n"
    "リブ     A×Ｂ×.ａ×b                  Ｒ-Ｇ     板厚            数量"
)

OCR_3D_3_2 = (
    "表面処理 ユ二ク園\n"
    "L8++$+8+!    300    8ー7キリ\n"
    "          25台\n              180\n"
    "    プレス部センターリング\n"
    "        発注%                               スライトベース SS41   磨黒\n"
    "        指示撫キゅ養ＵＩ6普通許容養\n"
    "        指示ナキ角面ｎＬ・ｎノ裏     韓虫差h７、穴公差H了ノ墓\n"
    "              三角法\n"
)

MEASURED = [("3d_4", OCR_3D_4), ("3d_4_1", OCR_3D_4_1), ("3d_3_2", OCR_3D_3_2)]


def test_the_three_thrown_away_fixtures_are_kept() -> None:
    for name, text in MEASURED:
        assert form_without_drawing_geometry(text) is False, name


def test_they_were_thrown_away_for_the_reason_recorded() -> None:
    """The order/quote word really is the only kind marker that survives the fax.

    If this stops holding, the fixtures are being kept for some other reason and the
    regression test above is no longer pinning what it claims to.
    """
    for name, text in MEASURED:
        assert infer_doc_kind(text) in ("order_form", "quote_request"), name


def test_a_real_cover_sheet_is_still_refused() -> None:
    """The gate has to still work, or it is not a gate.

    A quote request with contact details and no manufacturing content anywhere.
    """
    cover = "株式会社テスト TEL 03-1234 FAX 03-1235 部品見積依頼書 客先名 アサヒ 御中 納期"
    assert form_without_drawing_geometry(cover) is True


def test_a_cover_sheet_naming_a_tolerance_is_kept() -> None:
    """Deliberate: a page specifying how the part is made is a page worth modelling.

    Saying "form" about a drawing discards the part; saying "drawing" about a form costs
    one extraction. The gate is written to fail in the cheap direction.
    """
    assert form_without_drawing_geometry(
        "株式会社テスト TEL 03-1234 部品見積依頼書 客先名 板厚 3.2 穴公差 H7"
    ) is False
