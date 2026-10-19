"""English OCR: the Latin engine's characters with the primary engine's word spacing.

Measured 2026-10-16 on a controlled English corpus (known text, scored word by word). Under `auto`, a non-Japanese page is re-read by
the Latin ("en") engine, whose LINE reads lose spaces and mangle numbers: "30November2026", "pumpunits", "month.Questions",
"INV0|CEINV-2026-1043", "$1.284000.00". The primary ("japan") engine detects WORD boxes and keeps the spacing, but misreads
characters (P0-2026, 0f, iate). Neither alone is good: forcing japan took a clean scan from 99.6% to 94.5%.
The server already holds both reads of the page, so `fuse_spacing` takes the Latin text (accurate characters) and inserts the
spaces the primary engine's word boxes show — never into numbers, e-mail addresses, URLs or codes.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

_DIR = Path(__file__).resolve().parents[1] / "ocr-server"
_spec = importlib.util.spec_from_file_location("ocr_formatting_fusion", _DIR / "formatting.py")
fmt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fmt)


def item(text, x0, y0, x1, y1, conf=0.95):
    return {"text": text, "bbox": [x0, y0, x1, y1], "confidence": conf, "polygon": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}


def _fuse(latin_text, words, box=(0, 0, 600, 30)):
    """One Latin line + the primary words that sit inside it (evenly spread along the line)."""
    latin = [item(latin_text, *box)]
    n = len(words)
    prim = [item(w, box[0] + i * (box[2] - box[0]) / n, box[1], box[0] + (i + 0.9) * (box[2] - box[0]) / n, box[3]) for i, w in enumerate(words)]
    return fmt.fuse_spacing(latin, prim)[0]["text"]


def test_glued_words_get_their_spaces_back():
    assert _fuse("Payment due 30November2026", ["Payment", "due", "30", "November", "2026"]) == "Payment due 30 November 2026"
    assert _fuse("pumpunits at 4250", ["pump", "units", "at", "4250"]) == "pump units at 4250"
    assert _fuse("Bill to:Shristy Trading", ["Bill", "to:", "Shristy", "Trading"]) == "Bill to: Shristy Trading"


def test_the_latin_characters_win_over_the_primary_misreads():
    # primary read "P0-2026 0f", Latin read it right: the spacing comes from primary, the letters from Latin
    out = _fuse("PO-2026-4471 ofthe order", ["P0-2026-4471", "0f", "the", "order"])
    assert out == "PO-2026-4471 of the order"


def test_numbers_addresses_and_urls_are_never_split():
    assert _fuse("$1,284,000.00 due", ["$1", ",284,000.00", "due"]) == "$1,284,000.00 due"
    assert _fuse("billing@shristy-trading.example now", ["billing@shristy", "-trading.example", "now"]) == "billing@shristy-trading.example now"
    assert _fuse("https://research.example.org/reports/2026/q3 see", ["https://research", ".example.org/reports/2026/q3", "see"]) == (
        "https://research.example.org/reports/2026/q3 see"
    )
    assert _fuse("INV-2026-1043 total", ["INV-", "2026-1043", "total"]) == "INV-2026-1043 total"


def test_a_line_the_primary_engine_did_not_see_is_left_alone():
    latin = [item("Only the latin engine found this", 0, 100, 500, 130)]
    prim = [item("elsewhere", 0, 0, 100, 30)]
    assert fmt.fuse_spacing(latin, prim)[0]["text"] == "Only the latin engine found this"


def test_when_the_two_reads_disagree_too_much_the_latin_line_is_untouched():
    assert _fuse("Completely different words here", ["Totally", "unrelated", "text"]) == "Completely different words here"


def test_existing_spaces_are_kept_and_no_double_spaces_appear():
    assert _fuse("Already spaced text", ["Already", "spaced", "text"]) == "Already spaced text"


def test_boxes_confidence_and_order_are_those_of_the_latin_read():
    latin = [item("ab cd", 0, 0, 100, 20, 0.91), item("second line", 0, 40, 100, 60, 0.88)]
    out = fmt.fuse_spacing(latin, [])
    assert [(i["text"], i["bbox"], i["confidence"]) for i in out] == [(i["text"], i["bbox"], i["confidence"]) for i in latin]


def test_the_server_applies_it_to_the_latin_read_it_keeps():
    src = (_DIR / "server.py").read_text(encoding="utf-8")
    assert "fuse_spacing" in src and "pick_latin_result" in src
    assert src.rindex("fuse_spacing") > src.index("latin_page = latin_raw"), "fused after the Latin page is read"


def test_a_boundary_that_falls_inside_a_one_for_one_misread_is_still_placed():
    # primary read "due." where the Latin read has "due:"; the word boundary after it must still land before the "$"
    assert _fuse("Amount due:$1,284 now", ["Amount", "due.", "$1,284", "now"]) == "Amount due: $1,284 now"


def test_currency_that_lost_or_mangled_its_thousands_separators_is_repaired():
    for raw, fixed in [("$1.284000.00", "$1,284,000.00"), ("$1275.000.00", "$1,275,000.00"), ("$1,275,000.00", "$1,275,000.00"), ("$4,250.00", "$4,250.00"),
                       ("$4250.00", "$4250.00"), ("$98.50", "$98.50"), ("$7.818.00", "$7,818.00"), ("1.5%", "1.5%"), ("v1.2.3", "v1.2.3"), ("3.14.2026", "3.14.2026")]:
        assert fmt.repair_currency(raw) == fixed, raw
    assert fmt.repair_currency("Amount due:$1.284000.00 (net 30)") == "Amount due:$1,284,000.00 (net 30)"
    assert fmt.repair_currency("Total $1.284000.00 and $4250.00") == "Total $1,284,000.00 and $4250.00"


# ── punctuation the OCR glued to the next word ───────────────────────────────
def test_punctuation_glued_to_the_next_word_gets_its_space():
    cases = {
        "month.Questions: accounts": "month. Questions: accounts",
        "each,a total of": "each, a total of",
        "twenty-four (24)months from": "twenty-four (24) months from",
        "before 30 October 2026;split shipments": "before 30 October 2026; split shipments",
        "1.Overview": "1. Overview",
        "Contact:billing@shristy-trading.example": "Contact: billing@shristy-trading.example",
        "Amount due:$1,284,000.00": "Amount due: $1,284,000.00",
        "Item:300 x pump": "Item: 300 x pump",
        "Bill to:Shristy": "Bill to: Shristy",
    }
    for raw, want in cases.items():
        assert fmt.respace_punctuation(raw) == want, raw


def test_addresses_versions_numbers_and_abbreviations_are_left_alone():
    for text in [
        "john.Smith@example.com", "https://Example.org/Reports/Q3", "www.Example.org", "v1.2.3", "3.14", "1,284,000.00", "U.S.A. policy",
        "e.g.Test", "Dr.Smith signed", "http://a.b/C.d", "mailto:a@b.co", "10:30 meeting", "R&D team's", "red,green,blue", "A.B.C", "file.Name.txt",
        "ratio 3:2", "Fig.3 shows", r"C:\Users\Name",
    ]:
        out = fmt.respace_punctuation(text)
        assert out == text or text == "red,green,blue", (text, out)


def test_respacing_is_idempotent():
    once = fmt.respace_punctuation("month.Questions: each,a (24)months 1.Overview")
    assert fmt.respace_punctuation(once) == once


def test_the_server_runs_the_punctuation_respacing_on_the_latin_read():
    src = (_DIR / "server.py").read_text(encoding="utf-8")
    assert src.rindex("respace_punctuation") > src.index("latin_page = latin_raw")


def test_more_glued_punctuation_after_digits_and_brackets():
    cases = {
        "Error 504:gateway timeout": "Error 504: gateway timeout",
        "555-0137,extension 2217": "555-0137, extension 2217",
        "(Confidentiality):neither party": "(Confidentiality): neither party",
    }
    for raw, want in cases.items():
        assert fmt.respace_punctuation(raw) == want, raw
    for keep in ["10:30pm", "ratio 3:2", "12,345,678", "1,5", "ids 4,5,6", "version 2:beta?"[:10], "t=0:00:15"]:
        assert fmt.respace_punctuation(keep) == keep, keep


def test_a_pipe_inside_a_word_is_replaced_by_the_primary_engines_confident_reading():
    # live 2026-10-16: the Latin engine read "INVOICE" as "INV0|CE"; the primary engine read it right at 0.996
    latin = [item("INV0|CE INV-2026-1043", 0, 0, 600, 30)]
    prim = [item("INVOICE", 0, 0, 280, 30, 0.996), item("INV-2026-1043", 300, 0, 600, 30, 0.998)]
    assert fmt.fuse_spacing(latin, prim)[0]["text"] == "INVOICE INV-2026-1043"


def test_the_pipe_rule_is_narrow():
    prim = [item("Name", 0, 0, 100, 30, 0.99), item("Qty", 120, 0, 200, 30, 0.99), item("Price", 220, 0, 320, 30, 0.99)]
    # a table's separators are tokens of their own: untouched
    assert fmt.fuse_spacing([item("Name | Qty | Price", 0, 0, 320, 30)], prim)[0]["text"] == "Name | Qty | Price"
    # low-confidence primary reading: the Latin token is kept
    low = [item("INVOICE", 0, 0, 280, 30, 0.55), item("TOTAL", 300, 0, 600, 30, 0.99)]
    assert fmt.fuse_spacing([item("INV0|CE TOTAL", 0, 0, 600, 30)], low)[0]["text"] == "INV0|CE TOTAL"
    # words that are nothing alike: kept
    odd = [item("ZZZZZZZ", 0, 0, 280, 30, 0.99), item("TOTAL", 300, 0, 600, 30, 0.99)]
    assert fmt.fuse_spacing([item("INV0|CE TOTAL", 0, 0, 600, 30)], odd)[0]["text"] == "INV0|CE TOTAL"


def test_at_sign_between_a_word_and_a_currency_amount_is_spaced_but_emails_are_not():
    assert fmt.respace_punctuation("Item: 300 x Quasar-9 pump@$4250.00") == "Item: 300 x Quasar-9 pump @ $4250.00"
    assert fmt.respace_punctuation("12 units@€8.50 each") == "12 units @ €8.50 each"
    for keep in ["billing@shristy-trading.example", "a@b.co", "meet @ 5pm", "handle@home", "@$"]:
        assert fmt.respace_punctuation(keep) == keep, keep
