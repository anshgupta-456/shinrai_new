"""Split e-mail addresses / decimals are put back from the PDF's own text; capital-I misreads are fixed only on the document's own evidence."""
from __future__ import annotations

from shinrai_ingest.text_hygiene import capital_words, fix_capital_il, repair_spaced_tokens

NATIVE = "Email: satyamjeeisc@ce.du.ac.in Others 13.7% Haryana. Visit https://tnpfot.du.ac.in/."


def test_a_split_email_address_is_whole_again() -> None:
    read = "ECHNOLOGY   satyamjeeisc@ce .du .ac .in      Contact: +91 9506921745"
    assert repair_spaced_tokens(read, NATIVE) == "ECHNOLOGY   satyamjeeisc@ce.du.ac.in      Contact: +91 9506921745"


def test_a_split_decimal_and_a_split_link_are_whole_again() -> None:
    assert repair_spaced_tokens("Others     13    .7%   Haryana", NATIVE) == "Others     13.7%   Haryana"
    assert "https://tnpfot.du.ac.in/" in repair_spaced_tokens("Visit https://tnpfot.du .ac .in/ now", NATIVE)


def test_a_token_that_is_already_whole_and_everything_else_is_untouched() -> None:
    read = "satyamjeeisc@ce.du.ac.in and 13.7% and some ordinary words   with   gaps"
    assert repair_spaced_tokens(read, NATIVE) == read


def test_the_blanks_must_stay_on_one_line() -> None:
    read = "satyamjeeisc@ce\n.du.ac.in"
    assert repair_spaced_tokens(read, NATIVE) == read


def test_a_token_touching_a_letter_or_digit_is_not_a_match() -> None:
    assert repair_spaced_tokens("x13 .7%", NATIVE) == "x13 .7%"
    assert repair_spaced_tokens("113 .7%", NATIVE) == "113 .7%"


def test_without_the_pdfs_own_text_nothing_changes() -> None:
    assert repair_spaced_tokens("a@b .c", "") == "a@b .c"
    assert repair_spaced_tokens("", NATIVE) == ""


def test_a_word_without_an_address_symbol_is_never_glued() -> None:
    assert repair_spaced_tokens("Hara yana and Har yana", "Haryana is a state") == "Hara yana and Har yana"


VOCAB = capital_words(["ICICI Bank ICICI Ltd ICICI Bank", "IClCl Bank IClCI"])


def test_capital_i_misreads_are_fixed_against_the_documents_own_spelling() -> None:
    assert fix_capital_il("IClCl Bank Ltd, IClCI branch, ICiCI, lCICI", VOCAB) == "ICICI Bank Ltd, ICICI branch, ICICI, ICICI"


def test_a_word_the_document_never_spells_that_way_is_left_alone() -> None:
    assert fix_capital_il("HELlO WORLD", capital_words(["HELLO WORLD HELLO HELLO"])) == "HELlO WORLD"  # l is an L here


def test_one_sighting_is_not_enough() -> None:
    assert fix_capital_il("IClCl", capital_words(["ICICI"])) == "IClCl"


def test_ordinary_words_and_names_are_untouched() -> None:
    text = "Illinois Bank Limited LinkedIn iPhone Alpha"
    assert fix_capital_il(text, VOCAB) == text
    assert fix_capital_il("IClCl", {}) == "IClCl"


# ── logo noise ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────
from shinrai_ingest.text_hygiene import is_logo_noise, remove_snippets  # noqa: E402


def test_a_short_low_confidence_word_in_the_header_of_a_well_read_page_is_logo_noise() -> None:
    assert is_logo_noise("eanwe", 0.69, 440.0, 3508.0, 0.94)
    assert is_logo_noise("4y", 0.52, 500.0, 3508.0, 0.94) is False  # has a digit


def test_real_text_is_never_dropped() -> None:
    assert not is_logo_noise("PAYMENT OPTIONS", 1.0, 630.0, 3508.0, 0.94)        # confident and long
    assert not is_logo_noise("Reward", 0.65, 440.0, 3508.0, 0.78)                # handwriting page: low mean confidence
    assert not is_logo_noise("Notes", 0.65, 2000.0, 3508.0, 0.94)                # not in the header zone
    assert not is_logo_noise("Introduction to RL", 0.6, 440.0, 3508.0, 0.94)     # longer than a logo word
    assert not is_logo_noise("hello", None, 100.0, 3508.0, 0.94)                 # not OCR (no confidence)
    assert not is_logo_noise("hello", 0.6, 100.0, 3508.0, None)                  # no page evidence


def test_removing_snippets_keeps_the_rest_and_drops_emptied_lines() -> None:
    text = "AuLnorI  eanwe\n  4y\n\n8.   PAYMENT OPTIONS\nThe options"
    assert remove_snippets(text, ["AuLnorI", "eanwe", "4y"]) == "\n8.   PAYMENT OPTIONS\nThe options"


def test_removing_a_snippet_that_is_not_there_changes_nothing() -> None:
    assert remove_snippets("abc\ndef", ["zzz", ""]) == "abc\ndef"


# ── missing spaces ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
from shinrai_ingest.text_hygiene import fix_missing_spaces  # noqa: E402


def test_a_function_word_glued_to_a_capitalised_word_and_a_glued_full_stop_are_split() -> None:
    assert fix_missing_spaces("available toAllottees for") == "available to Allottees for"
    assert fix_missing_spaces("GST additional ifApplicable") == "GST additional if Applicable"
    assert fix_missing_spaces("allotment letter.and GST") == "allotment letter. and GST"


def test_names_addresses_and_ordinary_words_are_left_alone() -> None:
    for text in ("iPhone LinkedIn JavaScript McDonald", "Visit example.com or file.in and a.b.c", "Total 4.5 and e.g. Tom", "The Authority and Inc. Ltd"):
        assert fix_missing_spaces(text) == text


# ── items the layout merge lost ──────────────────────────────────────────────────────────────────────────────────────────────────
from shinrai_ingest.text_hygiene import lost_items  # noqa: E402


def test_chart_labels_missing_from_the_page_text_are_found() -> None:
    page = "Bar Plot\n20\nvynnes 15\n0\n1 2 3 4 5\nXValues"
    items = ["Bar Plot", "30", "25", "20", "vynnes", "15", "10", "5", "0", "1", "2", "3", "4", "5", "XValues"]
    assert lost_items(items, page) == ["30", "25", "10"]  # "5" is a piece of "15" and of the x-axis row: present


def test_nothing_is_lost_when_the_page_text_holds_every_item() -> None:
    assert lost_items(["Hello world", "again"], "Hello   world\nagain") == []


def test_a_multi_word_item_is_lost_only_when_all_its_words_are_gone() -> None:
    assert lost_items(["two words"], "two other") == ["two words"]
    assert lost_items(["two words"], "words and two") == []


def test_the_boxes_of_a_decimal_the_page_text_holds_whole_are_not_lost() -> None:
    page = "Others 13.7% Haryana 12.7% and 42.2%"
    assert lost_items(["13", ".7%", "12", ".7%", "42", ".2%"], page) == []
