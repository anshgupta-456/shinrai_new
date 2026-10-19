"""Text files are decoded by what they ARE, not assumed to be UTF-8.

Measured 2026-10-15 on the live sidecar: a Shift-JIS .txt/.md, an EUC-JP .txt and a UTF-16 .txt all came back as mojibake
("�Ɩ��ϑ��_��"), a Shift-JIS .html was refused with a 415, and the CSV parser (the only one that tried legacy encodings) decoded
EUC-JP as Shift-JIS half-width katakana. Japanese offices still produce these files every day.
"""
from __future__ import annotations

import pytest
from shinrai_ingest.adapters.liteparse_text import LiteParseTextParser
from shinrai_ingest.parsers.csv import CsvParser
from shinrai_ingest.parsers.markdown import MarkdownParser
from shinrai_ingest.text_decode import decode_text, sniff_html_charset

JA = "業務委託契約書\n委託料は月額38万円とし、毎月25日までに支払うものとする。\n担当：田中健一\n"
JA_EXT = "株式会社①②③ ㈱テスト ㈲サンプル №5 ℡ 03-1234-5678 ＮＥＣ特殊文字 髙橋 﨑山"  # cp932 / NEC / IBM extensions


@pytest.mark.parametrize(
    "label,data",
    [
        ("utf-8", JA.encode("utf-8")),
        ("utf-8 with BOM", b"\xef\xbb\xbf" + JA.encode("utf-8")),
        ("utf-16 LE BOM", b"\xff\xfe" + JA.encode("utf-16-le")),
        ("utf-16 BE BOM", b"\xfe\xff" + JA.encode("utf-16-be")),
        ("utf-16 LE no BOM", JA.encode("utf-16-le")),
        ("utf-16 BE no BOM", JA.encode("utf-16-be")),
        ("shift-jis", JA.encode("cp932")),
        ("euc-jp", JA.encode("euc-jp")),
        ("iso-2022-jp", JA.encode("iso2022_jp")),
    ],
)
def test_each_japanese_encoding_round_trips(label, data):
    assert decode_text(data) == JA, label


def test_windows_extensions_of_shift_jis_survive():
    # plain `shift_jis` rejects every one of these; cp932 is the superset Windows actually writes
    assert decode_text(JA_EXT.encode("cp932")) == JA_EXT


def test_euc_jp_is_not_mistaken_for_shift_jis_half_width_katakana():
    text = "ご注文ありがとうございます。納期は来週の水曜日です。"
    assert decode_text(text.encode("euc-jp")) == text
    assert decode_text(text.encode("cp932")) == text


def test_western_text_in_a_legacy_codepage_is_read_not_mangled():
    text = "Café résumé: prix 12,50 € — à bientôt, señor Muñoz"
    assert decode_text(text.encode("cp1252")) == text


def test_ascii_empty_and_garbage_never_raise():
    assert decode_text(b"") == ""
    assert decode_text(b"plain ascii\n") == "plain ascii\n"
    out = decode_text(bytes(range(256)) * 3)
    assert isinstance(out, str) and len(out) > 0


def test_utf8_is_authoritative_when_it_is_valid():
    # valid UTF-8 that would ALSO decode as something else must stay UTF-8
    text = "日本語 and english, ñ é ü"
    assert decode_text(text.encode("utf-8")) == text


@pytest.mark.parametrize(
    "head,expected",
    [
        (b"<html><head><meta charset='Shift_JIS'></head>", "cp932"),
        (b'<meta http-equiv="Content-Type" content="text/html; charset=EUC-JP">', "euc_jp"),
        (b'<meta charset="utf-8">', "utf_8"),
        (b"<html><body>no declaration</body>", None),
        (b'<meta charset="x-sjis">', "cp932"),
    ],
)
def test_the_html_charset_declaration_is_found(head, expected):
    assert sniff_html_charset(head) == expected


# ── the parsers use it ───────────────────────────────────────────────────────
def test_plain_text_parser_decodes_shift_jis_and_euc_jp_and_utf16():
    p = LiteParseTextParser(ocr=False)
    for enc in ("cp932", "euc-jp", "utf-16"):
        assert "委託料は月額38万円" in p.parse(JA.encode(enc), "memo.txt").text, enc


def test_markdown_parser_decodes_shift_jis():
    doc = MarkdownParser().parse(("# 議事録\n\n" + JA).encode("cp932"), "minutes.md")
    assert "議事録" in doc.text and "委託料は月額38万円" in doc.text


def test_csv_parser_decodes_euc_jp_and_cp932_extensions():
    csv_text = "品名,備考\nポンプ,㈱テスト①\n"
    assert "ポンプ\t㈱テスト①" in CsvParser().parse(csv_text.encode("cp932"), "a.csv").text
    assert "ポンプ\t在庫あり" in CsvParser().parse("品名,備考\nポンプ,在庫あり\n".encode("euc-jp"), "b.csv").text


def test_html_is_read_in_its_declared_charset_with_scripts_and_styles_dropped():
    html = (
        "<html><head><meta charset='Shift_JIS'><title>契約書</title><style>p{color:red}</style></head>"
        "<body><h1>業務委託契約書</h1><script>var secret=1;</script><p>委託料は月額38万円</p></body></html>"
    ).encode("cp932")
    doc = LiteParseTextParser(ocr=False).parse(html, "contract.html")
    assert "業務委託契約書" in doc.text and "委託料は月額38万円" in doc.text
    assert "secret" not in doc.text and "color:red" not in doc.text
    htm = LiteParseTextParser(ocr=False).parse("<p>ご注文ありがとう</p>".encode("euc-jp"), "x.htm")
    assert "ご注文ありがとう" in htm.text
